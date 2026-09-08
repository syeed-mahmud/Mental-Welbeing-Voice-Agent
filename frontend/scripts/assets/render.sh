#!/usr/bin/env bash
# Renders the social card and PNG favicons with headless Chrome.
# One-off: outputs are committed to public/, not built on Vercel.
#   bash scripts/assets/render.sh
set -euo pipefail
cd "$(dirname "$0")"
CHROME="${CHROME:-$(command -v google-chrome || command -v chromium || command -v chromium-browser)}"
shot() { # file.html WxH out.png
  "$CHROME" --headless=new --disable-gpu --no-sandbox --hide-scrollbars --force-device-scale-factor=1 \
    --default-background-color=00000000 \
    --window-size="$2" --virtual-time-budget=4000 --screenshot="$3" "file://$PWD/$1" >/dev/null 2>&1
}
shot og-card.html 1200,630 ../../public/og.png
# Maker portrait → WebP. Chrome encodes in-page (canvas.toDataURL); we read the data URLs back out of the DOM.
"$CHROME" --headless=new --disable-gpu --no-sandbox --allow-file-access-from-files --virtual-time-budget=15000 \
  --dump-dom "file://$PWD/portrait.html" 2>/dev/null \
  | python3 -c '
import re,sys,base64
d=sys.stdin.read(); assert "id=\"done\"" in d, "portrait render did not finish"
for w in (520,1040):
    b=base64.b64decode(re.search(rf"<pre id=\"w{w}\">data:image/webp;base64,([^<]+)</pre>",d).group(1))
    open(f"../../src/assets/syeed-{w}.webp","wb").write(b); print(f"  syeed-{w}.webp {len(b)//1024} KB")
'

shot apple-touch-frame.html 180,180 ../../public/apple-touch-icon.png
shot favicon-frame.html 32,32 ../../public/favicon-32.png
ls -la ../../public
