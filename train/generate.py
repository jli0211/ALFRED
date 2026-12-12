from openwakeword.custom import generate_training_data

generate_training_data(
    positive_phrases=["hey alfred", "alfred"],
    negative_phrases=["hey siri", "hey google", "alexa", "ok google"],
    output_dir="train/data",
    n_samples=1000,
    text_to_speech="piper"
)