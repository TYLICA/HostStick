"""Optional Chromium browser test; requires playwright and Chromium executable."""
import json,os,pathlib,shutil,subprocess,sys,tempfile,urllib.request
from test_assetto import setup,free,wait_for
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 from playwright.sync_api import sync_playwright
 with tempfile.TemporaryDirectory() as tmp:
    root=pathlib.Path(tmp)
    for n in ("core","panel","config","tests"):shutil.copytree(ROOT/n,root/n,ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT/"api.py",root/"api.py");setup(root);mods=root/"runtime/assetto/content/cars"
    for name,label in (("fixture_car","Example GT"),("custom_test","Custom race coupe")):
        folder=mods/name/"ui";folder.mkdir(parents=True,exist_ok=True)
        (folder/"ui_car.json").write_text(json.dumps({"name":label,"version":"1.0"}))
    port,game,native,plugin,timing,public=[free() for i in range(6)]
    url=f"http://127.0.0.1:{port}";proc=subprocess.Popen([sys.executable,"api.py","--port",str(port)],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
    try:
        wait_for(lambda:urllib.request.urlopen(url+"/api",timeout=1).read())
        with sync_playwright() as pw:
            executable=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium")
            kwargs={"executable_path":executable} if executable else {}
            browser=pw.chromium.launch(headless=True,args=["--no-sandbox","--disable-dev-shm-usage"],**kwargs)
            try:
                page=browser.new_page(viewport={"width":1450,"height":1200});errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(url+"/assetto.html");page.get_by_text("Custom race coupe",exact=True).first.wait_for()
                form=page.locator("#form");form.locator('[name="name"]').fill("browser-race");form.locator('[name="title"]').fill("Custom car race")
                form.locator('[name="track"]').fill("fixture_circuit");form.locator('[name="cars"]').fill("fixture_car");form.locator('[name="cars"]').blur()
                page.locator("#car-picker label").filter(has_text="Custom race coupe").locator("input").check()
                assert form.locator('[name="cars"]').input_value()=="fixture_car;custom_test"
                for key,value in (("game_port",game),("http_port",native),("plugin_port",plugin),("timing_port",timing)):form.locator(f'[name="{key}"]').fill(str(value))
                page.locator("#content-enabled").check();page.locator("#content-port").fill(str(public));page.locator("#content-host").fill("127.0.0.1")
                item=page.locator(".download-row").filter(has_text="Custom race coupe")
                item.locator('input[type="url"]').fill("https://example.com/custom.zip");item.locator("input").nth(1).fill("1.0")
                page.locator("#save").click();page.locator("#instances").get_by_text("○ browser-race",exact=True).wait_for()
                assert page.locator(".download-row").filter(has_text="Custom race coupe").locator('input[type="url"]').input_value()=="https://example.com/custom.zip"
                screenshot=os.environ.get("SCREENSHOT")
                if screenshot:page.locator("#download-card").screenshot(path=screenshot)
                page.locator("#start").click();page.locator("#open-player-page").wait_for()
                assert page.locator("#content-enabled").is_disabled()
                with page.expect_popup() as popup:page.locator("#open-player-page").click()
                join=popup.value;join.get_by_text("Custom car race",exact=True).wait_for()
                assert join.get_by_role("link",name="Download from author").get_attribute("href")=="https://example.com/custom.zip"
                assert not errors,errors
                page.locator("#stop").click();page.locator("#open-player-page").wait_for(state="hidden")
                print("PASS: real browser car checkbox, version/URL persistence, share enable, public player page, stop; no JS errors")
            finally:browser.close()
    finally:
        try:urllib.request.urlopen(urllib.request.Request(url+"/api/hoststick/shutdown",data=b"{}",headers={"Content-Type":"application/json"}),timeout=3)
        except Exception:pass
        try:proc.wait(20)
        except subprocess.TimeoutExpired:proc.terminate();proc.wait(5)
if __name__=="__main__":main()
