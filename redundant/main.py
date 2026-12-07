import os
import whisper
from pydub import AudioSegment


def transcribe_m4a_to_txt(audio_filename, chunk_length_min=10):
    # Get the current working directory
    current_dir = os.path.dirname(os.path.abspath(__file__)) if '__file__' in locals() else os.getcwd()

    audio_path = os.path.join(current_dir, audio_filename)

    # Check if the audio file exists
    if not os.path.exists(audio_path):
        print(f"Error: Could not find '{audio_filename}' in {current_dir}")
        return

    # Create the output text file name in the same directory
    base_name = os.path.splitext(audio_filename)[0]
    output_txt_path = os.path.join(current_dir, f"{base_name}_transcript.txt")

    print(f"Loading M4A audio file: {audio_filename}...")
    audio = AudioSegment.from_file(audio_path, format="mp3")

    # Convert chunk length to milliseconds (default: 10 minutes per chunk)
    chunk_length_ms = chunk_length_min * 60 * 1000
    chunks = [audio[i:i + chunk_length_ms] for i in range(0, len(audio), chunk_length_ms)]

    print(f"Split audio into {len(chunks)} chunks of ~{chunk_length_min} minutes each.")

    print("Loading Whisper model ('base')...")
    model = whisper.load_model("base")  # Change to "small" or "medium" if you need higher accuracy

    full_transcript = []

    for i, chunk in enumerate(chunks):
        chunk_filename = os.path.join(current_dir, f"temp_chunk_{i}.mp3")

        # Export chunk temporarily as mp3 for Whisper processing
        chunk.export(chunk_filename, format="mp3")

        print(f"Transcribing chunk {i + 1} of {len(chunks)}...")
        result = model.transcribe(chunk_filename, language="bg")
        full_transcript.append(result["text"])

        print(result["text"])

        # Clean up the temporary chunk file
        if os.path.exists(chunk_filename):
            os.remove(chunk_filename)

    # Save the combined text to a simple text file in the same directory
    with open(output_txt_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(full_transcript))

    print(f"\nTranscription complete!")
    print(f"Saved text file to: {output_txt_path}")


# --- CONFIGURATION ---
# Replace 'your_recording.m4a' with the exact name of your m4a file
audio_file_name = "temp_chunk_2.mp3"

# Run the script
transcribe_m4a_to_txt(audio_file_name, chunk_length_min=1)