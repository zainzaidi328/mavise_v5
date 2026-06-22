import sys
import os
import numpy as np

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.main import _generate_spectrogram_image

def test_spectrogram_generation():
    print("=== Testing Spectrogram Image Generation ===")
    
    # 1. Create a dummy audio waveform (1 second of 440 Hz sine wave + white noise)
    sr = 16000
    duration = 1.5
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    # Sine wave component (440 Hz)
    sine_wave = np.sin(2 * np.pi * 440 * t)
    # Noise component
    noise = np.random.normal(0, 0.2, len(t))
    dummy_audio = sine_wave + noise
    
    # Define temporary path for test image
    save_path = "temp_uploads/test_spec_output.png"
    os.makedirs("temp_uploads", exist_ok=True)
    
    if os.path.exists(save_path):
        os.remove(save_path)
        
    print(f"Generating test spectrogram image at {save_path}...")
    _generate_spectrogram_image(dummy_audio, sr, save_path, "Test Noisy Audio Spectrogram")
    
    if os.path.exists(save_path):
        print(f"SUCCESS: Spectrogram file successfully generated at {save_path}.")
        # Cleanup
        try:
            os.remove(save_path)
            print("Cleaned up test file.")
        except Exception as e:
            print(f"Cleanup warning: {e}")
    else:
        print("FAILED: Spectrogram file was not generated!")
        sys.exit(1)

if __name__ == "__main__":
    test_spectrogram_generation()
