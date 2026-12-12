# train/train.py
from openwakeword.custom import train

train(
    training_data_dir="train/data",
    output_dir="train/models",
    model_name="hey_alfred",
    epochs=100,
    batch_size=32
)