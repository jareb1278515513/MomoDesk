#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export ARDUINO_DIRECTORIES_DATA="$PWD/.runtime/data"
export ARDUINO_DIRECTORIES_DOWNLOADS="$PWD/.runtime/downloads"
export ARDUINO_DIRECTORIES_USER="$PWD/.runtime/user"
export ARDUINO_BUILD_CACHE_PATH="$PWD/.runtime/cache"
export ARDUINO_NETWORK_CONNECTION_TIMEOUT=240s
cli=.runtime/tools/arduino-cli
fqbn=esp32:esp32:esp32s3:CDCOnBoot=default,FlashSize=16M,FlashMode=qio,PSRAM=opi,PartitionScheme=app3M_fat9M_16MB,UploadSpeed=115200
flags="-DUSER_SETUP_LOADED -DST7789_DRIVER -DTFT_WIDTH=240 -DTFT_HEIGHT=240 -DTFT_INVERSION_ON -DTFT_MOSI=41 -DTFT_MISO=-1 -DTFT_SCLK=40 -DTFT_CS=39 -DTFT_DC=38 -DTFT_RST=42 -DSPI_FREQUENCY=40000000"
case "${1:-}" in
  install)
    url=https://espressif.github.io/arduino-esp32/package_esp32_index_cn.json
    "$cli" core update-index --additional-urls "$url"
    "$cli" core install esp32:esp32@2.0.12 --additional-urls "$url"
    "$cli" lib install ArduinoJson@6.21.2 "Adafruit NeoPixel@1.12.4" TFT_eSPI@2.5.0
    exit ;;
  test|build) ;;
  *) echo '用法：bash tools/firmware.sh install|test|build'; exit 2 ;;
esac
mkdir -p .runtime/generated
for file in sprites glyphs; do
  gzip -dc "firmware/assets/$file.h.gz" > ".runtime/generated/$file.h"
done
if [[ "$1" == test ]]; then
  for test in receiver render; do
    clang++ -std=c++17 -O2 -Wall -Wextra -I.runtime/generated \
      -I.runtime/user/libraries/ArduinoJson/src "firmware/tests/$test.cpp" -o ".runtime/$test"
    ".runtime/$test" > ".runtime/$test.raw"
    echo "$test 通过"
  done
else
  mkdir -p .runtime/MomoDesk
  cp firmware/MomoDesk/{MomoDesk.ino,display.h,receiver.h} .runtime/generated/*.h .runtime/MomoDesk/
  "$cli" compile --fqbn "$fqbn" --build-path "$PWD/.runtime/build" \
    --build-property "compiler.cpp.extra_flags=$flags" .runtime/MomoDesk
fi
