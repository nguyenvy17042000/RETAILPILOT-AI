"""Serve only the Blue Slate prototype and its three demo files on localhost."""

from argparse import ArgumentParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


HERE = Path(__file__).resolve().parent
DEMO = HERE.parents[1] / "outputs" / "retailpilot-kiotviet-demo-chuan"
ROUTES = {"/": HERE / "index.html"}
ROUTES.update({
    f"/{name}": HERE / name
    for name in ("index.html", "app.js", "sections.js", "style.css", "demo-data.js")
})
ROUTES.update({
    f"/outputs/{DEMO.name}/{name}": DEMO / name
    for name in ("01_hoa_don_chi_tiet.xlsx", "02_danh_sach_hang_hoa_ton_kho.xlsx", "03_dieu_kien_nhap_hang.xlsx")
})


class PreviewHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        if unquote(urlsplit(self.path).path) not in ROUTES:
            self.send_error(404)
            return None
        return super().send_head()

    def translate_path(self, path):
        return str(ROUTES[unquote(urlsplit(path).path)])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8503)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), PreviewHandler) as server:
        print(f"RetailPilot Blue Slate: http://127.0.0.1:{args.port}/", flush=True)
        server.serve_forever()
