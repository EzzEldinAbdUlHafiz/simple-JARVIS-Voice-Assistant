"""Tiny script that lists microphones and records two seconds of audio.

Used to verify PyAudio installs correctly and the built-in microphone
works before continuing with the build.
"""

import speech_recognition as sr


def list_microphones() -> None:
    """Print all available microphone device names."""
    print("Available microphones:")
    for index, name in enumerate(sr.Microphone.list_microphone_names()):
        print(f"  {index}: {name}")


def record_two_seconds() -> None:
    """Record two seconds from the default microphone and print a summary."""
    recognizer = sr.Recognizer()
    with sr.Microphone() as source:
        print("\nRecording for 2 seconds... speak now.")
        audio = recognizer.record(source, duration=2)
        print(f"Recorded {len(audio.frame_data)} bytes of audio.")
        print("Microphone test passed.")


def main() -> None:
    list_microphones()
    record_two_seconds()


if __name__ == "__main__":
    main()
