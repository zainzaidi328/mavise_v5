import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import torch
import torch.optim as optim
from torch.utils.tensorboard import SummaryWriter
from tqdm import tqdm

from data.dataset import get_dataloaders
from models.mavise_model import MAVISEGenerator
from training.losses import MaviseLoss
from training.metrics import Evaluator

N_FFT = 512
HOP_LENGTH = 160
WIN_LENGTH = 400


def _stft_batch(waveform, window, device):
    """waveform: (B, 1, T) -> complex STFT (B, F, T_stft)"""
    return torch.stft(
        waveform.squeeze(1),
        n_fft=N_FFT,
        hop_length=HOP_LENGTH,
        win_length=WIN_LENGTH,
        return_complex=True,
        window=window,
    )


def _istft_batch(magnitude, phase, window, length):
    """Reconstruct (B, T) waveform from magnitude/phase."""
    complex_stft = magnitude * torch.exp(1j * phase)
    return torch.istft(
        complex_stft,
        n_fft=N_FFT,
        hop_length=HOP_LENGTH,
        win_length=WIN_LENGTH,
        window=window,
        length=length,
    )


def _align_spectrogram_dims(estimated, reference):
    """Crop both spectrograms to the shared minimum time dimension."""
    t_est = estimated.shape[-1]
    t_ref = reference.shape[-1]
    t_min = min(t_est, t_ref)
    if t_est != t_min:
        estimated = estimated[..., :t_min]
    if t_ref != t_min:
        reference = reference[..., :t_min]
    return estimated, reference


def _run_batch(model, criterion, noisy_audio, clean_audio, video_frames, window, device, train=True):
    noisy_audio = noisy_audio.to(device)
    clean_audio = clean_audio.to(device)
    video_frames = video_frames.to(device)

    noisy_stft = _stft_batch(noisy_audio, window, device)
    clean_stft = _stft_batch(clean_audio, window, device)

    noisy_mag = torch.abs(noisy_stft).unsqueeze(1)
    clean_mag = torch.abs(clean_stft).unsqueeze(1)
    noisy_phase = torch.angle(noisy_stft)

    est_mag, _ = model(noisy_mag, video_frames)
    est_mag, clean_mag = _align_spectrogram_dims(est_mag, clean_mag)

    est_mag_sq = est_mag.squeeze(1)
    clean_mag_sq = clean_mag.squeeze(1)
    noisy_phase_sq = noisy_phase
    if noisy_phase_sq.shape[-1] != est_mag_sq.shape[-1]:
        noisy_phase_sq = noisy_phase_sq[..., : est_mag_sq.shape[-1]]

    est_wave = _istft_batch(est_mag_sq, noisy_phase_sq, window, length=clean_audio.shape[-1])
    ref_wave = clean_audio.squeeze(1)

    min_len = min(est_wave.shape[-1], ref_wave.shape[-1])
    est_wave = est_wave[..., :min_len]
    ref_wave = ref_wave[..., :min_len]

    loss, l1, snr = criterion(est_mag, clean_mag, est_wave, ref_wave)

    if train:
        loss.backward()

    return {
        "loss": loss.item(),
        "l1": l1.item(),
        "snr": snr.item() if torch.is_tensor(snr) else float(snr),
        "est_wave": est_wave.detach(),
        "ref_wave": ref_wave.detach(),
    }


def _evaluate_loader(model, criterion, loader, window, device, evaluator=None, max_batches=None):
    model.eval()
    totals = {"loss": 0.0, "l1": 0.0, "snr": 0.0}
    metric_totals = {"pesq": 0.0, "stoi": 0.0}
    metric_count = 0
    batches = 0

    with torch.no_grad():
        for batch_idx, (noisy_audio, clean_audio, video_frames) in enumerate(loader):
            if max_batches is not None and batch_idx >= max_batches:
                break

            stats = _run_batch(
                model, criterion, noisy_audio, clean_audio, video_frames, window, device, train=False
            )
            for key in totals:
                totals[key] += stats[key]
            batches += 1

            if evaluator is not None and evaluator.pesq is not None:
                metrics = evaluator.compute_metrics(stats["est_wave"], stats["ref_wave"])
                if metrics:
                    metric_totals["pesq"] += metrics.get("pesq", 0.0)
                    metric_totals["stoi"] += metrics.get("stoi", 0.0)
                    metric_count += 1

    if batches == 0:
        raise RuntimeError("No validation batches available.")

    result = {key: totals[key] / batches for key in totals}
    if metric_count > 0:
        result["pesq"] = metric_totals["pesq"] / metric_count
        result["stoi"] = metric_totals["stoi"] / metric_count
    return result


def train_model(
    data_dir,
    epochs=50,
    batch_size=4,
    lr=1e-4,
    save_dir="checkpoints",
    val_ratio=0.1,
    snr_db=0.0,
    snr_min=None,
    snr_max=None,
    noise_dir=None,
    num_workers=0,
    max_val_metric_batches=10,
):
    os.makedirs(save_dir, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    train_loader, val_loader, train_count, val_count = get_dataloaders(
        data_dir,
        batch_size=batch_size,
        val_ratio=val_ratio,
        num_workers=num_workers,
        snr_db=snr_db,
        snr_min=snr_min,
        snr_max=snr_max,
        noise_dir=noise_dir,
    )
    print(f"Training samples: {train_count}, validation samples: {val_count}")

    model = MAVISEGenerator(n_fft=N_FFT).to(device)
    criterion = MaviseLoss(alpha=0.5).to(device)
    optimizer = optim.Adam(model.parameters(), lr=lr)
    evaluator = Evaluator(sr=16000, device=str(device))
    window = torch.hann_window(WIN_LENGTH).to(device)

    writer = SummaryWriter(log_dir=os.path.join(save_dir, "logs"))
    best_val_loss = float("inf")
    global_step = 0

    print("Starting training...")
    for epoch in range(epochs):
        model.train()
        epoch_loss = 0.0
        epoch_l1 = 0.0
        epoch_snr = 0.0
        train_batches = 0

        pbar = tqdm(train_loader, desc=f"Epoch {epoch + 1}/{epochs}")
        for noisy_audio, clean_audio, video_frames in pbar:
            optimizer.zero_grad(set_to_none=True)
            stats = _run_batch(
                model,
                criterion,
                noisy_audio,
                clean_audio,
                video_frames,
                window,
                device,
                train=True,
            )
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=5.0)
            optimizer.step()

            epoch_loss += stats["loss"]
            epoch_l1 += stats["l1"]
            epoch_snr += stats["snr"]
            train_batches += 1
            global_step += 1

            pbar.set_postfix(
                {
                    "loss": f"{stats['loss']:.4f}",
                    "l1": f"{stats['l1']:.4f}",
                    "si_snr": f"{stats['snr']:.2f}",
                }
            )
            writer.add_scalar("Loss/train_step", stats["loss"], global_step)
            writer.add_scalar("Loss/train_l1_step", stats["l1"], global_step)
            writer.add_scalar("Loss/train_si_snr_step", stats["snr"], global_step)

        avg_train = {
            "loss": epoch_loss / train_batches,
            "l1": epoch_l1 / train_batches,
            "snr": epoch_snr / train_batches,
        }
        print(
            f"Epoch {epoch + 1} train loss={avg_train['loss']:.4f}, "
            f"l1={avg_train['l1']:.4f}, si_snr={avg_train['snr']:.2f}"
        )
        writer.add_scalar("Loss/train_epoch", avg_train["loss"], epoch)
        writer.add_scalar("Loss/train_l1_epoch", avg_train["l1"], epoch)
        writer.add_scalar("Loss/train_si_snr_epoch", avg_train["snr"], epoch)

        val_stats = _evaluate_loader(
            model,
            criterion,
            val_loader,
            window,
            device,
            evaluator=evaluator,
            max_batches=max_val_metric_batches,
        )
        print(
            f"Epoch {epoch + 1} val loss={val_stats['loss']:.4f}, "
            f"l1={val_stats['l1']:.4f}, si_snr={val_stats['snr']:.2f}"
        )
        writer.add_scalar("Loss/val_epoch", val_stats["loss"], epoch)
        writer.add_scalar("Loss/val_l1_epoch", val_stats["l1"], epoch)
        writer.add_scalar("Loss/val_si_snr_epoch", val_stats["snr"], epoch)
        if "pesq" in val_stats:
            writer.add_scalar("Metrics/val_pesq", val_stats["pesq"], epoch)
            writer.add_scalar("Metrics/val_stoi", val_stats["stoi"], epoch)
            print(
                f"Epoch {epoch + 1} val pesq={val_stats['pesq']:.2f}, "
                f"stoi={val_stats['stoi']:.2f}"
            )

        latest_path = os.path.join(save_dir, f"mavise_epoch_{epoch + 1}.pth")
        torch.save(model.state_dict(), latest_path)

        if val_stats["loss"] < best_val_loss:
            best_val_loss = val_stats["loss"]
            best_path = os.path.join(save_dir, "mavise_best.pth")
            torch.save(model.state_dict(), best_path)
            print(f"Saved new best checkpoint to {best_path}")

    writer.close()
    print("Training complete.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data_dir", type=str, default="data", help="Path to data directory")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--save_dir", type=str, default="checkpoints")
    parser.add_argument("--val_ratio", type=float, default=0.1)
    parser.add_argument("--snr_db", type=float, default=0.0,
                        help="Fixed SNR (dB) used when --snr_min/--snr_max are not set.")
    parser.add_argument("--snr_min", type=float, default=None,
                        help="Lower bound for per-sample random SNR (dB).")
    parser.add_argument("--snr_max", type=float, default=None,
                        help="Upper bound for per-sample random SNR (dB).")
    parser.add_argument("--noise_dir", type=str, default=None,
                        help="Optional dir of real-noise .wav files for augmentation.")
    parser.add_argument("--num_workers", type=int, default=0)
    args = parser.parse_args()
    train_model(
        data_dir=args.data_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        save_dir=args.save_dir,
        val_ratio=args.val_ratio,
        snr_db=args.snr_db,
        snr_min=args.snr_min,
        snr_max=args.snr_max,
        noise_dir=args.noise_dir,
        num_workers=args.num_workers,
    )
