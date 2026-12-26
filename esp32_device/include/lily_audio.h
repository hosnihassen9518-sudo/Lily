#pragma once

#include <sdkconfig.h>

#if defined(CONFIG_IDF_TARGET_ESP32C3) || defined(CONFIG_IDF_TARGET_ESP32C6)
#include <AudioFileSourceFS.h>
#include <AudioGeneratorMP3.h>
#include <AudioGeneratorWAV.h>
#include <AudioOutputI2S.h>
#include <memory>

class LilyAudio {
 public:
  bool setPinout(int bclk, int lrc, int dout);
  void setVolume(uint8_t volume);
  bool connecttoFS(fs::FS& filesystem, const char* path);
  bool isRunning();
  void stopSong();
  void loop();

 private:
  class I2SOutput : public AudioOutputI2S {
   public:
    bool begin() override;
  };

  std::unique_ptr<AudioFileSourceFS> source_;
  I2SOutput output_;
  AudioGeneratorMP3 mp3_;
  AudioGeneratorWAV wav_;
  AudioGenerator* decoder_ = nullptr;
};
#else
#include <Audio.h>

using LilyAudio = Audio;
#endif
