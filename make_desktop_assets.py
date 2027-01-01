from pathlib import Path
import shutil
from PIL import Image, ImageDraw
root=Path(__file__).resolve().parent
stage=root/"desktop_assets"/"web"
stage.mkdir(parents=True,exist_ok=True)
for name in ("index.html","app.js","styles.css","Visit-Relay-Logo.png"):
    shutil.copyfile(root/"web"/name,stage/name)
p=stage/"app.js";s=p.read_text(encoding="utf-8-sig")
old="(m.consent?'<button data-id="
assert s.count(old)==1
s=s.replace(old,"(false?'<button data-id=",1)
s=s.replace("Live API is not configured. Review the message, then open WhatsApp to send it yourself. No messages are sent automatically.","Windows Local Edition: outbound WhatsApp and manual sending are disabled. Review or cancel queued reminders.")
s=s.replace("WhatsApp Cloud API configured. Send only after checking the recipient and template.","Outbound messaging disabled in Windows Local Edition.")
s=s.replace("No background API delivery. See README for approved template configuration.","No outbound message delivery in this Windows Local Edition.")
p.write_text(s,encoding="utf-8")
p=stage/"index.html";s=p.read_text(encoding="utf-8-sig")
s=s.replace("Local workspace. No information is sent to a cloud service unless you explicitly configure and use one.","Windows Local Edition. Workspace records stay on this computer; outbound messaging is disabled.")
p.write_text(s,encoding="utf-8")
with Image.open(stage/"Visit-Relay-Logo.png") as im:
    im=im.convert("RGBA")
    im.thumbnail((256,256))
    # Keep the approved source artwork untouched. A light rounded icon plate
    # makes both navy and jade parts legible on dark and light Windows taskbars.
    square=Image.new("RGBA",(256,256),(0,0,0,0))
    draw=ImageDraw.Draw(square)
    draw.rounded_rectangle((7,7,248,248),radius=47,fill="#f6fbfa",outline="#d9eee9",width=3)
    square.alpha_composite(im,((256-im.width)//2,(256-im.height)//2-6))
    square.save(root/"desktop_assets"/"VisitRelay.ico",sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
