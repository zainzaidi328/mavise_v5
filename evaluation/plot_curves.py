"""Export training/validation curves from the TensorBoard logs to PNG images.

Run after training:
    python evaluation/plot_curves.py --logdir checkpoints/logs --out checkpoints/curves

Produces clean PNGs (loss, SI-SNR, PESQ, STOI) you can drop straight into the
FYP report / slides.
"""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from tensorboard.backend.event_processing.event_accumulator import EventAccumulator


def _series(acc, tag):
    if tag not in acc.Tags().get("scalars", []):
        return [], []
    ev = acc.Scalars(tag)
    return [e.step for e in ev], [e.value for e in ev]


def _plot(steps, values, title, xlabel, ylabel, out_path, color="#10b981"):
    if not steps:
        print(f"  (skip) no data for {title}")
        return
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(steps, values, color=color, linewidth=2)
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"  saved {out_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--logdir", default="checkpoints/logs")
    parser.add_argument("--out", default="checkpoints/curves")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    acc = EventAccumulator(args.logdir, size_guidance={"scalars": 0})
    acc.Reload()
    available = acc.Tags().get("scalars", [])
    print("Available tags:", available)

    # (tag, title, xlabel, ylabel, filename, color)
    plots = [
        ("Loss/train_epoch", "Training Loss (per epoch)", "Epoch", "Loss", "loss_train.png", "#ef4444"),
        ("Loss/val_epoch", "Validation Loss (per epoch)", "Epoch", "Loss", "loss_val.png", "#3b82f6"),
        ("Loss/train_l1_epoch", "Training L1 (spectrogram)", "Epoch", "L1", "l1_train.png", "#f59e0b"),
        ("Loss/train_si_snr_epoch", "Training SI-SNR", "Epoch", "SI-SNR (dB)", "sisnr_train.png", "#8b5cf6"),
        ("Loss/val_si_snr_epoch", "Validation SI-SNR", "Epoch", "SI-SNR (dB)", "sisnr_val.png", "#06b6d4"),
        ("Metrics/val_pesq", "Validation PESQ", "Epoch", "PESQ", "pesq_val.png", "#10b981"),
        ("Metrics/val_stoi", "Validation STOI", "Epoch", "STOI", "stoi_val.png", "#10b981"),
    ]

    for tag, title, xlabel, ylabel, fname, color in plots:
        steps, values = _series(acc, tag)
        _plot(steps, values, title, xlabel, ylabel, os.path.join(args.out, fname), color)

    # Combined train-vs-val loss overlay
    ts, tv = _series(acc, "Loss/train_epoch")
    vs, vv = _series(acc, "Loss/val_epoch")
    if ts and vs:
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.plot(ts, tv, label="Train", color="#ef4444", linewidth=2)
        ax.plot(vs, vv, label="Validation", color="#3b82f6", linewidth=2)
        ax.set_title("Train vs Validation Loss", fontsize=13, fontweight="bold")
        ax.set_xlabel("Epoch"); ax.set_ylabel("Loss")
        ax.grid(True, alpha=0.3); ax.legend()
        fig.tight_layout()
        out = os.path.join(args.out, "loss_train_val.png")
        fig.savefig(out, dpi=150); plt.close(fig)
        print(f"  saved {out}")

    print(f"\nDone. Curves written to: {args.out}")


if __name__ == "__main__":
    main()
