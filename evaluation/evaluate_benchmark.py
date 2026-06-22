"""Report-grade PESQ/STOI benchmark for MAVISE.

Unlike the live app (which has no clean reference and therefore can only show
reference-free PROXIES), this script evaluates the model on data that DOES have
a clean reference: it takes the clean GRID audio, adds synthetic noise at a known
SNR, runs the full deployed enhancement pipeline (model + spectral noise gate),
and reports TRUE intrusive PESQ (wide-band) and STOI for:

    * Noisy   vs Clean   (the unprocessed input — the baseline)
    * Enhanced vs Clean  (MAVISE output — should beat the baseline)

These are the numbers to put in the FYP report. The improvement
(Enhanced - Noisy) is what demonstrates the model actually works.

Usage:
    python evaluation/evaluate_benchmark.py --data_dir data --ckpt checkpoints/mavise_best.pth --snr_db 0 5 --max_samples 50
"""
import argparse
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import torch

from data.audio_utils import build_valid_pairs
from data.dataset import MaviseDataset
from inference.infer import MaviseInferencer
from training.metrics import Evaluator

N_FFT = 512
HOP_LENGTH = 160
WIN_LENGTH = 400


def _enhance_one(inferencer, window, noisy_audio, video_frames, device):
    """Run the deployed enhancement pipeline (model + spectral gate) on a single
    in-memory sample. Returns the enhanced waveform (1D tensor)."""
    noisy_audio = noisy_audio.to(device)            # (1, T)
    video_tensor = video_frames.unsqueeze(0).to(device)  # (1, T_v, C, H, W)

    noisy_stft = torch.stft(
        noisy_audio, n_fft=N_FFT, hop_length=HOP_LENGTH, win_length=WIN_LENGTH,
        window=window, return_complex=True,
    )
    noisy_mag = torch.abs(noisy_stft).unsqueeze(1)  # (1, 1, F, T)
    noisy_phase = torch.angle(noisy_stft).squeeze(0)  # (F, T)

    with torch.no_grad():
        clean_mag, _ = inferencer.model(noisy_mag, video_tensor)

    clean_mag_sq = clean_mag.squeeze(0).squeeze(0)  # (F, T)
    # Match the live pipeline: apply the same spectral noise gate
    clean_mag_sq = inferencer._spectral_noise_gate(clean_mag_sq)

    if noisy_phase.shape[-1] != clean_mag_sq.shape[-1]:
        t = min(noisy_phase.shape[-1], clean_mag_sq.shape[-1])
        noisy_phase = noisy_phase[..., :t]
        clean_mag_sq = clean_mag_sq[..., :t]

    complex_stft = clean_mag_sq * torch.exp(1j * noisy_phase)
    enhanced = torch.istft(
        complex_stft, n_fft=N_FFT, hop_length=HOP_LENGTH, win_length=WIN_LENGTH,
        window=window, length=noisy_audio.shape[-1],
    )
    return enhanced  # (T,)


def evaluate(data_dir, ckpt, snr_db_list, max_samples, device):
    device = torch.device(device)
    pairs = build_valid_pairs(data_dir)
    if not pairs:
        raise RuntimeError(
            f"No valid video/audio pairs found under '{data_dir}'. "
            "Run: python data/prepare_data.py --data_dir data"
        )

    inferencer = MaviseInferencer(ckpt, device=str(device))
    inferencer.model.eval()

    evaluator = Evaluator(sr=16000, device=str(device))
    if evaluator.pesq is None or evaluator.stoi is None:
        raise RuntimeError(
            "Real PESQ/STOI require torchmetrics + pesq + pystoi. Install with:\n"
            "    pip install torchmetrics pesq pystoi"
        )

    window = torch.hann_window(WIN_LENGTH).to(device)

    print(f"Found {len(pairs)} pairs. Evaluating up to {max_samples} samples per SNR.\n")

    for snr_db in snr_db_list:
        ds = MaviseDataset(pairs, snr_db=snr_db, is_train=True)  # is_train=True -> adds synthetic noise
        n = min(max_samples, len(ds))

        sums = {"noisy_pesq": 0.0, "noisy_stoi": 0.0, "enh_pesq": 0.0, "enh_stoi": 0.0}
        count = 0

        for i in range(n):
            try:
                noisy_audio, clean_audio, video_frames = ds[i]
            except Exception as e:
                print(f"  [skip sample {i}] {e}")
                continue

            try:
                enhanced = _enhance_one(inferencer, window, noisy_audio, video_frames, device)

                clean_1d = clean_audio.squeeze(0).to(device)
                noisy_1d = noisy_audio.squeeze(0).to(device)
                m = min(len(enhanced), len(clean_1d), len(noisy_1d))
                enhanced, clean_1d, noisy_1d = enhanced[:m], clean_1d[:m], noisy_1d[:m]

                noisy_metrics = evaluator.compute_metrics(noisy_1d, clean_1d)
                enh_metrics = evaluator.compute_metrics(enhanced, clean_1d)
                if not noisy_metrics or not enh_metrics:
                    continue

                sums["noisy_pesq"] += noisy_metrics["pesq"]
                sums["noisy_stoi"] += noisy_metrics["stoi"]
                sums["enh_pesq"] += enh_metrics["pesq"]
                sums["enh_stoi"] += enh_metrics["stoi"]
                count += 1
            except Exception as e:
                print(f"  [skip sample {i}] metric error: {e}")
                continue

        print(f"=== SNR {snr_db} dB  ({count} samples) ===")
        if count == 0:
            print("  No valid samples.\n")
            continue
        np_, ns = sums["noisy_pesq"] / count, sums["noisy_stoi"] / count
        ep, es = sums["enh_pesq"] / count, sums["enh_stoi"] / count
        print(f"  Noisy    (baseline) : PESQ {np_:.3f} | STOI {ns:.3f}")
        print(f"  Enhanced (MAVISE)   : PESQ {ep:.3f} | STOI {es:.3f}")
        print(f"  Improvement         : PESQ {ep - np_:+.3f} | STOI {es - ns:+.3f}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Report-grade PESQ/STOI benchmark for MAVISE.")
    parser.add_argument("--data_dir", type=str, default="data")
    parser.add_argument("--ckpt", type=str, default="checkpoints/mavise_best.pth")
    parser.add_argument("--snr_db", type=float, nargs="+", default=[0.0, 5.0],
                        help="One or more SNR levels (dB) to benchmark.")
    parser.add_argument("--max_samples", type=int, default=50,
                        help="Max samples to evaluate per SNR level.")
    parser.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()

    evaluate(args.data_dir, args.ckpt, args.snr_db, args.max_samples, args.device)
