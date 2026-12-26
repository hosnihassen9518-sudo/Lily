#include "lily_audio.h"

#if (defined(CONFIG_IDF_TARGET_ESP32C3) || defined(CONFIG_IDF_TARGET_ESP32C6)) && LILY_PROFILE != 1 && LILY_PROFILE != 2
#include <driver/i2s.h>
#include <new>

bool LilyAudio::I2SOutput::begin() {
  if (i2sOn) return true;

  const i2s_config_t config = {
      .mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_TX),
      .sample_rate = hertz,
      .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
      .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
      .communication_format = I2S_COMM_FORMAT_STAND_I2S,
      .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
      .dma_buf_count = dma_buf_count,
      .dma_buf_len = 128,
      .tx_desc_auto_clear = true,
      .mclk_multiple = I2S_MCLK_MULTIPLE_256,
  };
  if (i2s_driver_install(I2S_NUM_0, &config, 0, nullptr) != ESP_OK) return false;

  // The library stores its MCLK pin as an unsigned byte and cannot pass -1.
  const i2s_pin_config_t pins = {
      .mck_io_num = I2S_PIN_NO_CHANGE,
      .bck_io_num = bclkPin,
      .ws_io_num = wclkPin,
      .data_out_num = doutPin,
      .data_in_num = I2S_PIN_NO_CHANGE,
  };
  if (i2s_set_pin(I2S_NUM_0, &pins) != ESP_OK || i2s_zero_dma_buffer(I2S_NUM_0) != ESP_OK) {
    i2s_driver_uninstall(I2S_NUM_0);
    return false;
  }
  i2sOn = true;
  return true;
}

bool LilyAudio::setPinout(int bclk, int lrc, int dout) {
  return output_.SetPinout(bclk, lrc, dout);
}

void LilyAudio::setVolume(uint8_t volume) {
  const float level = min(volume, uint8_t{21}) / 21.0f;
  output_.SetGain(level * level);
}

bool LilyAudio::connecttoFS(fs::FS& filesystem, const char* path) {
  stopSong();
  source_.reset(new (std::nothrow) AudioFileSourceFS(filesystem, path));
  decoder_ = String(path).endsWith(".wav") ? static_cast<AudioGenerator*>(&wav_) : &mp3_;
  if (!source_ || !decoder_->begin(source_.get(), &output_)) {
    decoder_ = nullptr;
    source_.reset();
    return false;
  }
  return true;
}

bool LilyAudio::isRunning() {
  return decoder_ && decoder_->isRunning();
}

void LilyAudio::stopSong() {
  if (decoder_) {
    decoder_->stop();
    decoder_ = nullptr;
    source_.reset();
  }
}

void LilyAudio::loop() {
  if (decoder_ && !decoder_->loop()) {
    if (decoder_->isRunning()) {
      output_.flush();
    }
    stopSong();
  }
}
#endif
