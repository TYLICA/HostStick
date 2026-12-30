"""Real Chromium browser workflow; uses example hostname, not a live tunnel."""
import os, pathlib, shutil, sys, tempfile, subprocess, threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from core.api import HostStickAPI

def main():
    from playwright.sync_api import sync_playwright
    api=HostStickAPI();api.set_panel_prefs({"tutorial_seen":True})
    name="PLAYIT-TEST"
    api.server_manager.create_server(name,version="26.4",port=64005,management_port=64105)
    with patch.object(api.public_ipv4,"_lookup",return_value="203.0.113.42"):
        server=ThreadingHTTPServer(("127.0.0.1",0),api.create_handler())
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium"),args=["--no-sandbox","--disable-dev-shm-usage"])
                context=browser.new_context(viewport={"width":1450,"height":920},permissions=["clipboard-read","clipboard-write"])
                page=context.new_page();errors=[];page.on("pageerror",lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}/servers/{name}")
                row=page.locator("#playit-address-row")
                row.get_by_role("button",name="Set up").click(timeout=15000)
                assert "127.0.0.1:64005" in page.locator("#playit-modal").inner_text()
                page.locator("#playit-input").fill("https://example.tun.ply.gg")
                page.locator("#playit-save").click()
                page.locator("#playit-error").wait_for(state="visible")
                page.locator("#playit-input").fill("example.tun.ply.gg")
                page.locator("#playit-save").click()
                row.get_by_text("example.tun.ply.gg",exact=True).wait_for()
                assert "No relay connected" in page.locator("#server-address-card").inner_text()
                row.get_by_role("button",name="Copy").click()
                assert page.evaluate("navigator.clipboard.readText()")=="example.tun.ply.gg"
                page.reload()
                row.get_by_text("example.tun.ply.gg",exact=True).wait_for()
                if os.environ.get("SCREENSHOT"): page.locator("#server-address-card").screenshot(path=os.environ["SCREENSHOT"])
                row.get_by_role("button",name="Edit").click()
                page.locator("#playit-input").fill("")
                page.locator("#playit-save").click()
                row.get_by_text("No Playit address saved",exact=True).wait_for()
                assert not errors,errors
                browser.close()
            print("PASS: browser setup, invalid input, save, copy, reload, removal; separate HostStick relay.")
        finally: server.shutdown();server.server_close();t.join()

if __name__=="__main__":
    if "--fixture" in sys.argv: main()
    else:
        root=pathlib.Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            dst=pathlib.Path(tmp)
            for name in ("core","panel","config"):
                shutil.copytree(root/name,dst/name,ignore=shutil.ignore_patterns("__pycache__"))
            (dst/"tests").mkdir()
            script=dst/"tests"/pathlib.Path(__file__).name
            shutil.copyfile(__file__,script)
            subprocess.run([sys.executable,str(script),"--fixture"],cwd=dst,env=dict(os.environ,PYTHONPATH=str(dst)),check=True)
