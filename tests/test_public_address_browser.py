"""Optional actual Chromium UI workflow, using an example-only IPv4 fixture."""
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import subprocess
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from core.api import HostStickAPI

def main():
    from playwright.sync_api import sync_playwright
    api = HostStickAPI()
    api.set_panel_prefs({"tutorial_seen": True})
    name = "PUBLIC-IP-TEST"
    api.server_manager.create_server(name, version="26.4", software="vanilla",
                                     port=64005, management_port=64105)
    # Documentation-only address, injected only into browser test.
    with patch.object(api.public_ipv4, "_lookup", return_value="203.0.113.42"):
        server = ThreadingHTTPServer(("127.0.0.1", 0), api.create_handler())
        thread=threading.Thread(target=server.serve_forever, daemon=True);thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium"), args=["--no-sandbox","--disable-dev-shm-usage"])
                page=browser.new_page(viewport={"width":1450,"height":920})
                errors=[]
                page.on("pageerror", lambda e:errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}/servers/{name}")
                row=page.locator("#public-address-row")
                row.get_by_text("203.0.113.42:64005", exact=True).wait_for(timeout=15000)
                assert "External reachability is not verified" in page.locator("#public-address-hint").inner_text()
                page.locator("label:has(input[data-access-toggle=local])").click(timeout=5000)
                page.get_by_text("Local (LAN) is OFF.",exact=False).wait_for(timeout=10000)
                page.locator("label:has(input[data-access-toggle=local])").click(timeout=5000)
                page.get_by_text("External reachability is not verified",exact=False).wait_for(timeout=10000)
                assert "TCP 64005" in page.locator("#public-address-hint").inner_text()
                if os.environ.get("SCREENSHOT"):
                    page.locator("#server-address-card").screenshot(path=os.environ["SCREENSHOT"])
                assert not errors, errors
                browser.close()
            print("PASS: actual HostStick HTTP + Chromium Java detail page, example direct address, LAN toggle, warning.")
        finally:
            server.shutdown();server.server_close();thread.join()

if __name__=="__main__":
    if "--fixture" in sys.argv:
        main()
    else:
        root=pathlib.Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            dst=pathlib.Path(tmp)
            for name in ("core", "panel", "config"):
                shutil.copytree(root/name, dst/name, ignore=shutil.ignore_patterns("__pycache__"))
            (dst/"tests").mkdir()
            script=dst/"tests"/pathlib.Path(__file__).name
            shutil.copyfile(__file__, script)
            env=dict(os.environ, PYTHONPATH=str(dst))
            subprocess.run([sys.executable,str(script),"--fixture"],cwd=dst,env=env,check=True)

