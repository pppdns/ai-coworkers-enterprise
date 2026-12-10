#!/bin/sh
# Muxes the HyperFrames render, the score and the chapter markers into ../DEMO.mp4.
#
#   edit/encode.sh [crf]       from demo/, after `npx hyperframes render -o ../.build/master.mp4`
#
# CRF 20 keeps the film's text sharp at about 20 MB; raise it if the file grows past 30 MB.
set -eu
cd "$(dirname "$0")/.."
crf="${1:-20}"
ffmpeg -y -loglevel error -i .build/master.mp4 -i film/assets/score.m4a -i film/media/chapters.txt \
  -map 0:v -map 1:a -map_metadata 2 -map_chapters 2 \
  -c:v libx264 -preset slow -crf "$crf" -tune animation -pix_fmt yuv420p -r 30 -movflags +faststart \
  -c:a aac -b:a 128k -shortest ../DEMO.mp4
ls -lh ../DEMO.mp4
