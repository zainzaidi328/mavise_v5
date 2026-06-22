import os
import sys

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import torch
import torchaudio
import numpy as np
import cv2
from models.mavise_model import MAVISEGenerator
from data.preprocess_audio import load_audio
from data.preprocess_video import process_video, compute_lip_activity, compute_lip_activity_multi
from data.audio_utils import ensure_audio_for_video

# --- Optional pretrained post-denoiser (DeepFilterNet) ---
# Loaded lazily and cached. If the package isn't installed, post-denoising is
# silently skipped so the rest of the pipeline still works.
_DF_MODEL = None
_DF_STATE = None
_DF_AVAILABLE = None


def _shim_torchaudio_backend():
    """DeepFilterNet 0.5.x imports `torchaudio.backend.common.AudioMetaData`,
    which newer torchaudio (>=2.x) removed. We only ever pass tensors to
    DeepFilterNet's enhance(), so the file-IO helpers that actually need this
    are never called — we just need the import to succeed. Inject a tiny stub."""
    import sys
    import types
    if "torchaudio.backend.common" in sys.modules:
        return
    from dataclasses import dataclass

    @dataclass
    class AudioMetaData:
        sample_rate: int = 0
        num_frames: int = 0
        num_channels: int = 0
        bits_per_sample: int = 0
        encoding: str = "UNKNOWN"

    backend_mod = sys.modules.get("torchaudio.backend") or types.ModuleType("torchaudio.backend")
    common_mod = types.ModuleType("torchaudio.backend.common")
    common_mod.AudioMetaData = AudioMetaData
    backend_mod.common = common_mod
    sys.modules["torchaudio.backend"] = backend_mod
    sys.modules["torchaudio.backend.common"] = common_mod


def _load_deepfilternet():
    """Lazy-load DeepFilterNet once. Returns True if usable."""
    global _DF_MODEL, _DF_STATE, _DF_AVAILABLE
    if _DF_AVAILABLE is not None:
        return _DF_AVAILABLE
    try:
        _shim_torchaudio_backend()
        from df.enhance import init_df
        _DF_MODEL, _DF_STATE, _ = init_df()
        _DF_AVAILABLE = True
        print("[POST-DENOISE] DeepFilterNet loaded.")
    except Exception as e:
        _DF_AVAILABLE = False
        print(f"[POST-DENOISE] DeepFilterNet unavailable, post-denoise disabled: {e}")
    return _DF_AVAILABLE


# --- Pretrained Voice Activity Detector (Silero VAD) — used ONLY for the
# "mute specific speaker" feature, to find precise speech segments. ---
_VAD_MODEL = None
_VAD_AVAILABLE = None


def _load_vad():
    """Lazy-load Silero VAD once. Returns True if usable."""
    global _VAD_MODEL, _VAD_AVAILABLE
    if _VAD_AVAILABLE is not None:
        return _VAD_AVAILABLE
    try:
        from silero_vad import load_silero_vad
        _VAD_MODEL = load_silero_vad()
        _VAD_AVAILABLE = True
        print("[MUTE] Silero VAD loaded.")
    except Exception as e:
        _VAD_AVAILABLE = False
        print(f"[MUTE] Silero VAD unavailable, using lip-only muting: {e}")
    return _VAD_AVAILABLE


class MaviseInferencer:
    def __init__(self, checkpoint_path, device='cpu'):
        self.device = torch.device(device)
        self.model = MAVISEGenerator(n_fft=512).to(self.device)
        if os.path.exists(checkpoint_path):
            self.model.load_state_dict(torch.load(checkpoint_path, map_location=self.device))
            print(f"Loaded checkpoint from {checkpoint_path}")
        else:
            print("Checkpoint not found, using uninitialized model.")
        
        self.model.eval()
        
    def enhance(self, video_path, audio_path=None, face_index=0, mode='enhance', lip_activity=None, apply_post_denoise=True):
        if not audio_path:
            input_audio_path = ensure_audio_for_video(video_path)
            if not input_audio_path:
                input_audio_path = video_path
        else:
            input_audio_path = audio_path
        
        # 1. Process Video
        # crop_lips=False: the Colab model was trained on full frames, so match that here.
        video_frames = process_video(video_path, target_size=(96, 96), face_index=face_index, crop_lips=False) # (T, C, H, W)
        if video_frames.shape[0] == 0:
            raise ValueError("No frames extracted from video")
            
        video_tensor = torch.from_numpy(video_frames).unsqueeze(0).to(self.device) # (1, T, C, H, W)
        
        # 2. Process Audio
        try:
            noisy_audio = load_audio(input_audio_path, target_sr=16000) # (1, Time)
        except Exception as e:
            raise ValueError(f"Failed to load audio: {e}")
            
        # Length matching based on video
        max_frames = video_tensor.shape[1]
        if max_frames == 0:
            raise ValueError("Video has 0 frames after processing.")

        # Use the FULL audio. Do NOT truncate by a frame-rate assumption: that
        # cropped the tail for any source that wasn't a clean 25 fps (webcam /
        # browser recordings are often ~20 fps or variable-frame-rate, and even a
        # re-encoded clip can report a wrong fps). The extracted audio length is
        # the true recording duration; the video encoder's frames are interpolated
        # onto the audio timeline during fusion regardless of fps, so no temporal
        # information is lost by keeping the audio intact.
        expected_audio_samples = noisy_audio.shape[1]
        if expected_audio_samples == 0:
            raise ValueError("Audio is empty; cannot enhance.")
        noisy_audio_proc = noisy_audio
            
        noisy_audio_proc = noisy_audio_proc.unsqueeze(0).to(self.device) # (1, 1, Time)
        
        # STFT
        window = torch.hann_window(400).to(self.device)
        noisy_stft = torch.stft(noisy_audio_proc.squeeze(1), n_fft=512, hop_length=160, win_length=400, return_complex=True, window=window)
        noisy_mag = torch.abs(noisy_stft).unsqueeze(1) # (1, 1, F, T_stft)
        noisy_phase = torch.angle(noisy_stft)
        
        # 3. Model Forward
        with torch.no_grad():
            clean_mag, mask = self.model(noisy_mag, video_tensor)
            
        # 4. Inverse STFT with Original Phase
        clean_mag_sq = clean_mag.squeeze(0).squeeze(0) # (F, T_stft)
        noisy_phase_sq = noisy_phase.squeeze(0) # (F, T_stft)
        noisy_mag_sq = noisy_mag.squeeze(0).squeeze(0) # (F, T_stft)

        # 4a. Spectral noise gate (post-filter). The model leaves residual
        # stationary background noise; this reference-free Wiener-style gate
        # estimates a per-frequency noise floor from the quietest frames of the
        # enhanced magnitude and attenuates bins dominated by that noise.
        clean_mag_sq = self._spectral_noise_gate(clean_mag_sq)

        # Reconstruct complex STFT
        complex_stft = clean_mag_sq * torch.exp(1j * noisy_phase_sq)

        # Inverse STFT
        enhanced_waveform = torch.istft(complex_stft, n_fft=512, hop_length=160, win_length=400, window=window)

        # 4b. Optional pretrained post-denoiser (DeepFilterNet). Audio-only stage
        # that removes real-world background noise the audio-visual model leaves
        # behind. Skipped silently if DeepFilterNet isn't installed. Also skipped
        # for the MUTE action: muting just silences a speaker, so the heavy
        # noise-polish stage isn't needed there and only adds latency.
        if apply_post_denoise and mode != 'enhance_selected':
            enhanced_waveform = self._post_denoise(enhanced_waveform, sr=16000)

        # VOLUME NORMALIZATION for enhancement
        orig_max = noisy_audio_proc.abs().max()
        enh_max = enhanced_waveform.abs().max()
        if enh_max > 0 and orig_max > 0:
            enhanced_waveform = enhanced_waveform * (orig_max / enh_max)

        # Speaker muting is applied LAST, AFTER volume normalization, so the muted
        # segments stay silent instead of being re-amplified back to full volume.
        if mode == 'enhance_selected':
            # MUTE the selected speaker: silence the audio during frames where
            # their lips are moving. (Heuristic — without true voice separation,
            # any speech overlapping the selected speaker is muted too.)
            enhanced_waveform = self._apply_lip_gate(enhanced_waveform, video_path, face_index, mute=True)

        return enhanced_waveform.cpu().unsqueeze(0) # (1, Time)

    def _spectral_noise_gate(self, mag, strength=1.5, floor=0.06, noise_percentile=0.15):
        """Reference-free Wiener-style spectral gate on a magnitude spectrogram (F, T).

        Estimates a per-frequency noise magnitude from the quietest frames and
        attenuates time-frequency bins dominated by that noise. `strength`
        controls aggressiveness (higher = more suppression), `floor` is the
        minimum retained gain (prevents over-suppression artifacts)."""
        if mag.numel() == 0 or mag.shape[-1] < 4:
            return mag
        # Per-frequency noise estimate from the low-energy tail across time
        noise_mag = torch.quantile(mag, noise_percentile, dim=1, keepdim=True)  # (F, 1)
        noise_mag = noise_mag * strength
        # Wiener-like soft gain in [floor, 1]
        power = mag ** 2
        gain = power / (power + noise_mag ** 2 + 1e-8)
        gain = torch.clamp(gain, min=floor, max=1.0)
        # Smooth the gain over time to avoid musical noise
        gain = torch.nn.functional.avg_pool1d(
            gain.unsqueeze(0), kernel_size=3, stride=1, padding=1
        ).squeeze(0)
        return mag * gain

    def _post_denoise(self, waveform_1d, sr=16000):
        """Run the enhanced waveform through DeepFilterNet (pretrained, audio-only)
        to remove residual real-world background noise. Returns the input
        unchanged if DeepFilterNet is unavailable or errors out."""
        if not _load_deepfilternet():
            return waveform_1d
        try:
            import torchaudio
            from df.enhance import enhance as df_enhance

            df_sr = _DF_STATE.sr()
            wav = waveform_1d.detach().cpu().float().unsqueeze(0)  # (1, T)
            if sr != df_sr:
                wav_in = torchaudio.functional.resample(wav, sr, df_sr)
            else:
                wav_in = wav

            out = df_enhance(_DF_MODEL, _DF_STATE, wav_in)  # (1, T) at df_sr

            if sr != df_sr:
                out = torchaudio.functional.resample(out, df_sr, sr)
            out = out.squeeze(0).to(waveform_1d.device)
            print(f"[POST-DENOISE] DeepFilterNet applied. peak={out.abs().max():.4f}")
            return out
        except Exception as e:
            print(f"[POST-DENOISE] failed, returning pre-denoise audio: {e}")
            return waveform_1d

    def _apply_lip_gate(self, waveform, video_path, face_index, floor=0.08, mute=False):
        """Gate the waveform by the selected speaker's lip activity.

        mute=False -> KEEP the selected speaker (attenuate when their lips are
                      inactive). mute=True -> MUTE the selected speaker (silence
                      the audio when their lips ARE moving). Returns the waveform
                      unchanged if lip activity cannot be computed."""
        if mute:
            # ONE MediaPipe pass for all faces (fast), instead of a separate full
            # pass per face. Gives the selected speaker's activity plus every other
            # real face's activity in a single decode.
            try:
                acts, _ = compute_lip_activity_multi(video_path, max_faces=3, stride=3)
            except Exception as e:
                print(f"[SPEAKER_GATE] Lip-activity gating skipped: {e}")
                return waveform
            if not acts or face_index >= len(acts):
                return waveform
            activity = acts[face_index]
            if activity is None or len(activity) == 0:
                return waveform
            other_activities = [
                acts[i] for i in range(len(acts))
                if i != face_index and acts[i] is not None
                and len(acts[i]) > 1 and float(np.max(acts[i])) > 0.05
            ]
            single_speaker = len(other_activities) == 0
            gain_env = self._mute_envelope(
                waveform, activity,
                other_activities=other_activities,
                single_speaker=single_speaker,
            ).to(waveform.device)
            muted_pct = float((gain_env < 0.5).float().mean()) * 100
            print(f"[SPEAKER_GATE] mute face={face_index} "
                  f"({'single' if single_speaker else f'{len(other_activities)+1} speakers'}): "
                  f"muted {muted_pct:.1f}% of audio")
            return waveform * gain_env

        # Keep mode: selected speaker speaking -> 1 (kept); silent -> floor.
        try:
            activity = compute_lip_activity(video_path, face_index=face_index)
        except Exception as e:
            print(f"[SPEAKER_GATE] Lip-activity gating skipped: {e}")
            return waveform
        if activity is None or len(activity) == 0:
            return waveform
        act = torch.from_numpy(activity).float().to(waveform.device)
        gain = floor + (1.0 - floor) * torch.clamp(act * 1.5, 0.0, 1.0)
        gain_env = torch.nn.functional.interpolate(
            gain.view(1, 1, -1), size=waveform.shape[0], mode='linear', align_corners=False
        ).view(-1)
        return waveform * gain_env

    @staticmethod
    def _speaking_score(activity, win):
        """Per-frame 'is this mouth moving like speech' score, scale-corrected.

        Uses local mouth MOVEMENT (frame-to-frame change of lip openness), smoothed
        over a window, then z-scored over the whole clip so two people's different
        mouth sizes/resting openness become directly comparable. Speaking frames
        score high (>0), listening/still frames score low (<0)."""
        a = activity.detach().cpu().float()
        nn_ = a.shape[0]
        if nn_ < 2:
            return torch.zeros(nn_)
        mv = torch.zeros(nn_)
        mv[1:] = (a[1:] - a[:-1]).abs()  # mouth-movement magnitude
        k = max(1, 2 * win + 1)
        sm = torch.nn.functional.avg_pool1d(
            mv.view(1, 1, -1), kernel_size=k, stride=1, padding=win
        ).view(-1)
        mu, sd = sm.mean(), sm.std()
        if float(sd) < 1e-6:
            return torch.zeros(nn_)
        return (sm - mu) / sd

    def _mute_envelope(self, waveform, activity, sr=16000, fps=25.0,
                       other_activities=None, single_speaker=True):
        """Per-sample gain (1.0 keep, 0.0 mute) that silences the selected speaker.

        Silero VAD -> per-frame speech mask (is ANYONE speaking?). Attribution:
          * single_speaker -> the one person owns all speech -> mute it all.
          * multi-speaker -> per-FRAME attribution: at each moment, the face whose
            mouth is moving more (scale-corrected, z-scored movement) owns that
            frame. Frame-level (not per-segment) so it tracks turn-taking even when
            VAD merges continuous conversation into one long segment.
        Falls back to dilated lip-only muting if VAD is unavailable."""
        n = waveform.shape[0]
        act = torch.as_tensor(activity, dtype=torch.float32)
        # Selected speaker's lip-active frames (dilated to bridge inter-syllable gaps)
        active = (act > 0.06).float().view(1, 1, -1)
        active = torch.nn.functional.max_pool1d(
            active, kernel_size=15, stride=1, padding=7
        ).view(-1)
        # Other faces' raw activity (frame-aligned) for relative attribution.
        others = []
        for oa in (other_activities or []):
            others.append(torch.as_tensor(oa, dtype=torch.float32))
        spf = sr / fps  # audio samples per video frame
        pad = int(0.10 * sr)  # 100 ms edge padding to catch onset/offset leakage
        bridge = int(0.20 * sr)  # merge muted regions separated by <200 ms
        n_frames = act.shape[0]

        if _load_vad():
            try:
                from silero_vad import get_speech_timestamps
                wav_cpu = waveform.detach().cpu().float()
                # More sensitive VAD: lower threshold + built-in edge padding so
                # quiet/short speech bits are not missed.
                segments = get_speech_timestamps(
                    wav_cpu, _VAD_MODEL, sampling_rate=sr,
                    threshold=0.3, min_speech_duration_ms=50,
                    min_silence_duration_ms=80, speech_pad_ms=120,
                )
                # --- Frame-level speech mask from VAD (is ANYONE speaking?) ---
                speech_frame = torch.zeros(n_frames)
                for seg in segments:
                    a = max(0, min(int(seg["start"]), n))
                    b = max(0, min(int(seg["end"]), n))
                    if b <= a:
                        continue
                    f0 = int(a / spf)
                    f1 = min(n_frames, max(f0 + 1, int(b / spf)))
                    speech_frame[f0:f1] = 1.0

                # --- Frame-level attribution (which face is speaking now?) ---
                if single_speaker:
                    owner_sel = torch.ones(n_frames)
                else:
                    # Compare scale-corrected mouth-movement per frame. A frame is
                    # attributed to the selected speaker only when (a) their mouth is
                    # actually moving above their own average (sel_score > 0) AND
                    # (b) they out-move EVERY other face by a clear margin. The
                    # margin + positivity guard stops the OTHER speaker's frames
                    # from being grabbed when both move a little (the over-muting).
                    win = max(2, int(0.4 * fps))
                    margin = 0.35  # z-score dominance the selected face must show
                    sel_score = self._speaking_score(act, win)
                    owner_sel = (sel_score > 0.0).float()
                    for o in others:
                        os_ = self._speaking_score(o, win)
                        m = min(os_.shape[0], n_frames)
                        cmp = torch.ones(n_frames)
                        cmp[:m] = (sel_score[:m] >= os_[:m] + margin).float()
                        owner_sel = owner_sel * cmp

                mute_frame = speech_frame * owner_sel  # 1 where selected speaker talks

                # Upsample the per-frame decision to a per-sample mute mask.
                mute_mask = torch.nn.functional.interpolate(
                    mute_frame.view(1, 1, -1), size=n, mode="nearest"
                ).view(-1)
                mute_mask = (mute_mask > 0.5).float()

                # Edge padding: dilate to catch speech onset/offset leakage.
                if pad > 0 and mute_mask.any():
                    kp = 2 * pad + 1
                    mute_mask = torch.nn.functional.max_pool1d(
                        mute_mask.view(1, 1, -1), kernel_size=kp, stride=1, padding=pad
                    ).view(-1)
                # Morphological closing: bridge short unmuted gaps between muted
                # regions so residual speech can't leak through the seams.
                if bridge > 0 and mute_mask.any():
                    k = 2 * bridge + 1
                    mute_mask = torch.nn.functional.max_pool1d(
                        mute_mask.view(1, 1, -1), kernel_size=k, stride=1, padding=bridge
                    ).view(-1)
                    # erode back so we don't over-extend beyond the padded edges
                    keep = 1.0 - mute_mask
                    keep = torch.nn.functional.max_pool1d(
                        keep.view(1, 1, -1), kernel_size=k, stride=1, padding=bridge
                    ).view(-1)
                    mute_mask = 1.0 - keep
                return 1.0 - mute_mask
            except Exception as e:
                print(f"[MUTE] VAD path failed, using lip-only: {e}")

        # Fallback: lip-only, upsample frame mask to samples
        gain_frames = (1.0 - active).view(1, 1, -1)
        return torch.nn.functional.interpolate(
            gain_frames, size=n, mode="linear", align_corners=False
        ).view(-1)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--audio", required=False)
    parser.add_argument("--output", default="enhanced.wav")
    parser.add_argument("--ckpt", default="checkpoints/mavise_best.pth")
    args = parser.parse_args()
    
    inferencer = MaviseInferencer(args.ckpt)
    waveform = inferencer.enhance(args.video, args.audio)
    import soundfile as sf
    sf.write(args.output, waveform.squeeze().cpu().numpy(), 16000)
    print(f"Saved enhanced audio to {args.output}")
