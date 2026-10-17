while read n u; do
  CHROME_PATH=/usr/bin/google-chrome lighthouse "$u" --only-categories=performance --form-factor=mobile --output=json --output-path=lh/$n.json --chrome-flags="--headless=new --no-sandbox --disable-gpu" --quiet --max-wait-for-load=60000 >/dev/null 2>lh/$n.err || echo "$n failed"
  echo "$n done"
done < urls.txt
