#!/bin/bash
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT/data/media_tour"; mkdir -p seg
FONT="/usr/share/fonts/truetype/sand-box/google/Noto Sans/NotoSans-VariableFont_wdth,wght.ttf"
HERO="$ROOT/web/public/media/hero-light.mp4"
D=4.5; FPS=30
cap() { printf '%s' "$2" > seg/$1.txt; }
cap 1 "Sign in. Your workspace opens on real data; the pitch demo is a separate, fictional workspace."
cap 2 "Day one: what the operator handles from the first day."
cap 3 "Ask the course: every answer cites the lesson it comes from."
cap 4 "Onboarding: intake in, a 30/60/90-day plan out, waiting for a coach to approve."
cap 5 "Work reviewer: score ads and scripts against the course rules."
cap 6 "Approval queue: nothing goes out until a person approves it."
cap 7 "Accountability: a weekly sweep flags who is slipping and why."
cap 8 "Command centre: the whole programme on one screen."
printf '%s' "Operator" > seg/t1.txt
printf '%s' "A short tour of the pitch demo workspace. Every name and number in it is fictional." > seg/t2.txt
printf '%s' "Demo data is fictional. Every outgoing message waits for approval." > seg/e1.txt
N=(x signin dayone coach onboarding reviewer-ex queue accountability command)
for i in 1 2 3 4 5 6 7 8; do
  F=135
  nice -n 15 ionice -c3 ffmpeg -loglevel error -y -loop 1 -framerate $FPS -t $D -i ${N[$i]}.png -vf "scale=3840:2160,zoompan=z='1+0.035*on/$F':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1920x1080:fps=$FPS,drawtext=fontfile='$FONT':textfile=seg/$i.txt:fontsize=28:fontcolor=0xf7f7f5:box=1:boxcolor=0x1c1c1a@0.88:boxborderw=16:x=(w-text_w)/2:y=h-text_h-56,format=yuv420p" -c:v libx264 -preset medium -crf 18 -threads 2 seg/s$i.mp4
done
# title over the hero loop, end card over the hero still
nice -n 15 ionice -c3 ffmpeg -loglevel error -y -i $HERO -t 4 -vf "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=$FPS,drawtext=fontfile='$FONT':textfile=seg/t1.txt:fontsize=64:fontcolor=0x1c1c1a:x=120:y=h/2-90,drawtext=fontfile='$FONT':textfile=seg/t2.txt:fontsize=30:fontcolor=0x1c1c1a:x=120:y=h/2+10,format=yuv420p" -an -c:v libx264 -preset medium -crf 18 -threads 2 seg/s0.mp4
nice -n 15 ionice -c3 ffmpeg -loglevel error -y -i $HERO -ss 2 -t 4 -vf "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=$FPS,drawtext=fontfile='$FONT':textfile=seg/t1.txt:fontsize=64:fontcolor=0x1c1c1a:x=120:y=h/2-90,drawtext=fontfile='$FONT':textfile=seg/e1.txt:fontsize=30:fontcolor=0x1c1c1a:x=120:y=h/2+10,format=yuv420p" -an -c:v libx264 -preset medium -crf 18 -threads 2 seg/s9.mp4
# assemble with 0.5 s crossfades, then the web encode (MP4 only) + poster
python3 - <<'PY'
import subprocess
durs=[4]+[4.5]*8+[4]; X=0.5; ins=[]; fc=[]; prev="[0:v]"; acc=durs[0]
for i in range(10): ins+=["-i",f"seg/s{i}.mp4"]
for k in range(1,10):
    off=acc-X; out=f"[x{k}]" if k<9 else "[vout]"; fc.append(f"{prev}[{k}:v]xfade=transition=fade:duration={X}:offset={off:.3f}{out}"); prev=out; acc=off+durs[k]
subprocess.run(["nice","-n","15","ffmpeg","-loglevel","error","-y",*ins,"-filter_complex",";".join(fc),"-map","[vout]","-c:v","libx264","-preset","slow","-crf","18","-threads","2","tour_master.mp4"],check=True)
PY
M="$ROOT/web/public/media"
nice -n 15 ffmpeg -loglevel error -y -i tour_master.mp4 -an -c:v libx264 -preset slow -crf 27 -tune stillimage -movflags +faststart -pix_fmt yuv420p -threads 2 "$M/tour.mp4"
ffmpeg -loglevel error -y -ss 2 -i "$M/tour.mp4" -frames:v 1 -vf scale=1280:-1 -c:v libwebp -quality 74 "$M/tour-poster.webp"
echo "tour rebuilt: $M/tour.mp4"
