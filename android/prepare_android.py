"""Prepare Android package assets from exact local server/UI files, never data."""
from pathlib import Path
import shutil
from PIL import Image
root=Path(__file__).resolve().parent.parent
main=root/'android/app/src/main'
python=main/'python'
shutil.copyfile(root/'server.py',python/'server.py')
web=main/'assets/web'
web.mkdir(parents=True,exist_ok=True)
for filename in ('index.html','app.js','styles.css','Visit-Relay-Logo.png'):
    shutil.copyfile(root/'web'/filename,web/filename)
p=web/'app.js'
s=p.read_text(encoding='utf-8-sig')
needle="(m.consent?'<button data-id="
assert s.count(needle)==1
s=s.replace(needle,"(false?'<button data-id=",1)
s=s.replace("Live API is not configured. Review the message, then open WhatsApp to send it yourself. No messages are sent automatically.","Local Android preview: outbound messaging is disabled. Review or cancel queued reminders.")
s=s.replace("WhatsApp Cloud API configured. Send only after checking the recipient and template.","Outbound messaging disabled in local preview.")
s=s.replace("No background API delivery. See README for approved template configuration.","No outbound message delivery in this local preview.")
s=s.replace("Allow pop-ups for this local site to open WhatsApp.","Outbound delivery is disabled.")
p.write_text(s,encoding='utf-8')
p=web/'index.html'
s=p.read_text(encoding='utf-8-sig')
s=s.replace("Private by design · Stored on this computer","Private by design · Stored on this device")
s=s.replace("Local workspace. No information is sent to a cloud service unless you explicitly configure and use one.","Local Android preview. Records stay in this app; outbound messaging is disabled.")
p.write_text(s,encoding='utf-8')
(main/'res/mipmap-hdpi').mkdir(parents=True,exist_ok=True)
with Image.open(web/'Visit-Relay-Logo.png') as im:
    im=im.convert('RGBA'); im.thumbnail((144,144))
    icon=Image.new('RGBA',(144,144),(0,0,0,0));icon.alpha_composite(im,((144-im.width)//2,(144-im.height)//2))
    icon.save(main/'res/mipmap-hdpi/ic_launcher.png')

