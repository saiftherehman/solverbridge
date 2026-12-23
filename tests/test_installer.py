"""Tests for the Python installer: tool choice, downloads with resume (local web server, no
internet), registries and alias file, and the Gmsh and OpenCourant recipes with small fake
archives. Everything runs in a temporary folder; ~/.bashrc is never touched."""

import contextlib
import http.server
import importlib.util
import io
import os
import shutil
import sys
import tarfile
import tempfile
import threading
import types
import unittest
from unittest import mock
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "installer"))

import catalog                   # noqa: E402
import fetch                     # noqa: E402
import install                   # noqa: E402
import platforms                 # noqa: E402
import recipes                   # noqa: E402
import recipes_windows           # noqa: E402

PAYLOAD = bytes(range(256)) * 400          # 100 KB test file


class RangeHandler(http.server.BaseHTTPRequestHandler):
    """Serves PAYLOAD at /file with Range support (206, 416); everything else is 404."""

    def do_GET(self):
        if self.path != "/file":
            self.send_error(404)
            return
        start = 0
        wanted = self.headers.get("Range", "")
        if wanted.startswith("bytes="):
            start = int(wanted[6:].split("-")[0])
            if start >= len(PAYLOAD):
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % len(PAYLOAD))
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(PAYLOAD) - 1, len(PAYLOAD)))
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(PAYLOAD) - start))
        self.end_headers()
        self.wfile.write(PAYLOAD[start:])

    def log_message(self, *args):
        pass


class Catalog(unittest.TestCase):

    def test_track_adds_miniforge_first(self):
        self.assertEqual(catalog.resolve(["design"])[0], "miniforge")
        self.assertIn("ccx", catalog.resolve(["design"]))

    def test_old_name_and_tools(self):
        tools = catalog.resolve(["openradioss", "paraview"])
        self.assertIn("opencourant", tools)
        self.assertNotIn("openradioss", tools)
        self.assertLess(tools.index("opencourant"), tools.index("paraview"))   # tracks.conf order

    def test_no_choice_means_everything(self):
        tools, _ = catalog.read()
        self.assertEqual(set(catalog.resolve([])), set(tools) | {"miniforge"})

    def test_windows_needs_conda_for_documents_only(self):
        import importlib
        self.addCleanup(importlib.reload, catalog)
        self.addCleanup(setattr, platforms, "WINDOWS", platforms.WINDOWS)
        platforms.WINDOWS = True
        importlib.reload(catalog)
        self.assertNotIn("miniforge", catalog.resolve(["ccx", "gmsh", "mystran"]))
        self.assertEqual(catalog.resolve(["reports"]), ["miniforge", "reports"])

    def test_unknown_choice(self):
        with self.assertRaises(catalog.UnknownChoice):
            catalog.resolve(["nastran-solver-x"])


class Downloads(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), RangeHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = os.path.join(self.dir, "file")
        self.log = os.path.join(self.dir, "file.log")
        for name, value in (("RETRY_PAUSE", 0), ("PAGE_PAUSE", 0), ("TRIES", 2)):
            self.addCleanup(setattr, fetch, name, getattr(fetch, name))
            setattr(fetch, name, value)

    def read(self):
        with open(self.path, "rb") as f:
            return f.read()

    def test_full_download(self):
        self.assertTrue(fetch.download(self.url + "/file", self.path, self.log))
        self.assertEqual(self.read(), PAYLOAD)

    def test_resume(self):
        with open(self.path, "wb") as f:
            f.write(PAYLOAD[:30000])
        self.assertTrue(fetch.download(self.url + "/file", self.path, self.log))
        self.assertEqual(self.read(), PAYLOAD)
        with open(self.log) as f:
            self.assertIn("resumed at 30000", f.read())

    def test_complete_file_answers_416(self):
        with open(self.path, "wb") as f:
            f.write(PAYLOAD)
        self.assertTrue(fetch.download(self.url + "/file", self.path, self.log))
        self.assertEqual(self.read(), PAYLOAD)

    def test_missing_file_fails_after_retries(self):
        tries = []
        self.assertFalse(fetch.download(self.url + "/nothing", self.path, self.log, on_retry=tries.append))
        self.assertEqual(tries, [1])

    def test_size_and_pages(self):
        self.assertEqual(fetch.remote_size(self.url + "/file"), len(PAYLOAD))
        self.assertTrue(fetch.reachable(self.url + "/file"))
        self.assertFalse(fetch.reachable(self.url + "/nothing"))
        self.assertEqual(fetch.text(self.url + "/nothing"), "")
        self.assertEqual(fetch.text("file:///etc/passwd"), "")          # web addresses only
        self.assertFalse(fetch.download("file:///etc/passwd", self.path, self.log))


class Certificates(unittest.TestCase):
    """truststore first, then certifi, then Python's default."""

    def trust(self, **modules):
        fetch.trust.cache_clear()
        self.addCleanup(fetch.trust.cache_clear)
        with mock.patch.dict(sys.modules, modules):
            return fetch.trust()

    def test_truststore_first(self):
        fake = types.SimpleNamespace(SSLContext=lambda protocol: "system context")
        self.assertEqual(self.trust(truststore=fake), ("truststore", "system context"))

    def test_certifi_without_truststore(self):
        if not importlib.util.find_spec("certifi"):
            self.skipTest("certifi not installed")
        name, context = self.trust(truststore=None)
        self.assertEqual(name, "certifi")
        self.assertGreater(context.cert_store_stats()["x509_ca"], 0)

    def test_python_default_without_either(self):
        self.assertEqual(self.trust(truststore=None, certifi=None), ("python default", None))


class Installing(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.dl = os.path.join(self.dir, "downloads")
        self.prefix = os.path.join(self.dir, "solverbridge")
        os.makedirs(self.dl)
        os.makedirs(os.path.join(self.prefix, "bin"))
        os.makedirs(os.path.join(self.prefix, "install_logs"))
        self.ins = install.Installer([], self.dl, self.prefix)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_registries_keep_other_tools(self):
        with open(self.ins.reg_alias, "w") as f:
            f.write("gmsh|gmsh|/old/gmsh|gmsh|mesher\nccx|ccx|/x/ccx|ccx -i job|solver\n")
        open(self.ins.reg_status, "w").close()
        self.ins.current = "gmsh"
        self.ins.alias("gmsh", "/new/gmsh", "gmsh", "mesher")
        self.ins.ok("Gmsh")
        self.ins.write_registries()
        names = [l.split("|")[2] for l in self.ins.aliases]
        self.assertEqual(names, ["/x/ccx", "/new/gmsh"])        # install order: ccx before gmsh
        self.assertEqual(self.ins.summary, ["OK       Gmsh"])

    def test_refreshed_miniforge_keeps_its_status(self):
        with open(self.ins.reg_status, "w") as f:
            f.write("miniforge|OK       Miniforge -> /x/miniforge3\n")
        self.ins.current = "miniforge"                          # earlier Miniforge: command only
        self.ins.alias("conda_on", "/x/conda_on", "conda_on", "conda")
        self.ins.current = "gmsh"
        self.ins.ok("Gmsh")
        self.ins.write_registries()
        self.assertEqual(self.ins.summary, ["OK       Miniforge -> /x/miniforge3", "OK       Gmsh"])

    @unittest.skipIf(os.name == "nt", "Linux only")
    def test_alias_file_without_bashrc(self):
        os.environ["NO_BASHRC"] = "1"
        self.addCleanup(os.environ.pop, "NO_BASHRC")
        self.ins.aliases = ["ccx|ccx|/x/ccx|ccx -i job|solver"]
        self.ins.write_alias_file()
        with open(self.ins.aliases_file) as f:
            text = f.read()
        self.assertIn('export PATH="%s:$PATH"' % self.ins.bin, text)
        self.assertIn("alias ccx='/x/ccx'", text)

    @unittest.skipIf(os.name == "nt", "Linux only")
    def test_gmsh_from_wheel(self):
        wheel = os.path.join(self.dl, "gmsh-9.1.0-py2.py3-none-manylinux_2_24_x86_64.whl")
        with zipfile.ZipFile(wheel, "w") as z:
            z.writestr("gmsh.py", "VERSION = '9.1.0'\n")
            z.writestr("gmsh-9.1.0.data/data/lib/libgmsh.so.9.1", "not a real library")
            z.writestr("gmsh-9.1.0.data/scripts/gmsh", "import gmsh\nprint(gmsh.VERSION)\n")
        recipes.gmsh(self.ins)
        self.assertEqual(self.ins.summary[-1].split("|")[1].split()[:2], ["OK", "Gmsh"])
        self.assertIn("9.1.0", self.ins.summary[-1])
        self.assertTrue(os.path.islink(os.path.join(self.prefix, "gmsh")))
        self.assertFalse(os.path.exists(os.path.join(self.prefix, ".gmsh-wheel")))

    def test_gmsh_archive_cannot_empty_install_folder(self):
        keep = os.path.join(self.prefix, "keep.txt")
        open(keep, "w").close()
        tgz = os.path.join(self.dl, "gmsh-1.0-Linux64.tgz")
        with tarfile.open(tgz, "w:gz") as tar:
            info = tarfile.TarInfo("./bin")
            info.type = tarfile.DIRTYPE
            tar.addfile(info)
        recipes.gmsh(self.ins)
        self.assertTrue(os.path.exists(keep))
        self.assertIn("FAILED", self.ins.summary[-1])

    def test_broken_opencourant_zip(self):
        with open(os.path.join(self.dl, "OpenCourant_linux64.zip"), "wb") as f:
            f.write(b"PK\x03\x04 cut short")
        recipes.opencourant(self.ins)
        self.assertIn("zip is incomplete", self.ins.summary[-1])

    def test_zip_cannot_write_outside_its_folder(self):
        archive = os.path.join(self.dl, "OpenCourant_linux64.zip")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("OpenCourant/exec/starter_linux64_gf", "x")
            z.writestr("../outside.txt", "x")
        with self.assertRaises(zipfile.BadZipFile):
            recipes.unzip(archive, self.prefix)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "outside.txt")))
        recipes.opencourant(self.ins)
        self.assertIn("FAILED", self.ins.summary[-1])

    def test_missing_download_is_skipped(self):
        recipes.paraview(self.ins)
        self.assertIn("SKIPPED", self.ins.summary[-1])


class WindowsRecipes(unittest.TestCase):
    """The Windows steps' file layout and .cmd wrappers, checked on any system with fake
    archives (whether the programs start is checked on Windows itself)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.dl = os.path.join(self.dir, "downloads")
        self.prefix = os.path.join(self.dir, "solverbridge")
        for folder in (self.dl, os.path.join(self.prefix, "bin"), os.path.join(self.prefix, "install_logs")):
            os.makedirs(folder)
        self.ins = install.Installer([], self.dl, self.prefix)
        self.ins.windows = True
        self.addCleanup(setattr, recipes_windows, "_starts", recipes_windows._starts)
        recipes_windows._starts = lambda cmd: "2.24"
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def zip(self, name, members):
        with zipfile.ZipFile(os.path.join(self.dl, name), "w") as z:
            for member in members:
                z.writestr(member, "x")

    def cmd(self, name):
        with open(os.path.join(self.prefix, "bin", name + ".cmd"), newline="") as f:
            return f.read()

    def test_commands_are_cmd_files(self):
        self.ins.link(r"C:\tools\ccx.exe", "ccx")
        self.assertEqual(self.cmd("ccx"), '@"C:\\tools\\ccx.exe" %*\r\n')
        self.assertFalse(os.path.lexists(os.path.join(self.prefix, "bin", "ccx")))

    def test_opencourant(self):
        self.zip("OpenCourant_win64.zip", ["OpenCourant/exec/starter_win64.exe", "OpenCourant/exec/engine_win64.exe"])
        recipes_windows.opencourant(self.ins)
        self.assertIn("OK", self.ins.summary[-1])
        run = self.cmd("opencourant")
        oc = os.path.join(self.prefix, "OpenCourant")
        self.assertIn('"%s\\exec\\starter_win64.exe" -i "%%~1"' % oc, run)
        self.assertNotIn("\n", run.replace("\r\n", ""))                      # Windows line ends only
        with open(os.path.join(oc, "oc_env.cmd")) as f:
            self.assertIn("intelOneAPI_runtime", f.read())
        self.assertIn("opencourant.cmd", self.cmd("openradioss"))
        self.assertIn("anim_to_vtk_win64.exe", self.cmd("oc_anim2vtk"))

    def test_opencourant_zip_without_programs(self):
        self.zip("OpenCourant_win64.zip", ["OpenCourant/README.md"])
        recipes_windows.opencourant(self.ins)
        self.assertIn("not in the zip", self.ins.summary[-1])

    def test_calculix_static_builds(self):
        self.zip("calculix_2.24_4win.zip", ["calculix_2.24_4win/ccx_i4.exe", "calculix_2.24_4win/ccx_i4_static.exe",
                                            "calculix_2.24_4win/cgx_STATIC.exe"])
        recipes_windows.ccx(self.ins)
        self.assertEqual([l.split()[0] for l in (s.split("|")[1] for s in self.ins.summary)], ["OK", "OK"])
        self.assertTrue(os.path.isfile(os.path.join(self.prefix, "calculix", "bin", "ccx.exe")))
        self.assertIn("ccx.exe", self.cmd("ccx"))

    def test_mystran_and_openfoam(self):
        open(os.path.join(self.dl, "mystran-19.0.0-windows-x86_64.exe"), "w").close()
        recipes_windows.mystran(self.ins)
        recipes_windows.openfoam(self.ins)
        self.assertIn("OK", self.ins.summary[0])
        self.assertIn("SKIPPED", self.ins.summary[1])
        self.assertIn("WSL", self.ins.summary[1])

    def test_gmsh_from_wheel(self):
        self.zip("gmsh-5.0.0-py2.py3-none-win_amd64.whl", ["gmsh.py", "gmsh-5.0.0.data/data/lib/gmsh-5.0.dll",
                                                            "gmsh-5.0.0.data/scripts/gmsh"])
        recipes_windows.gmsh(self.ins)
        dest = os.path.join(self.prefix, "gmsh-5.0.0-pypi")
        self.assertIn("OK", self.ins.summary[-1])
        self.assertTrue(os.path.isfile(os.path.join(dest, "lib", "gmsh-5.0.dll")))
        self.assertIn('PYTHONPATH=%s;' % dest, self.cmd("gmsh"))

    def test_paraview(self):
        name = "ParaView-6.2.1-Windows-Python3.12-msvc2017-AMD64"
        self.zip(name + ".zip", [name + "/bin/paraview.exe", name + "/bin/pvpython.exe", name + "/bin/pvbatch.exe"])
        recipes_windows.paraview(self.ins)
        self.assertIn("OK", self.ins.summary[-1])
        self.assertIn("pvbatch.exe", self.cmd("pvbatch"))

    def test_freecad_installer_without_elevation(self):
        open(os.path.join(self.dl, "FreeCAD_26.3-Windows-x86_64-installer.exe"), "w").close()
        folder = os.path.join(self.prefix, "freecad")
        calls = []

        def fake_run(cmd, log_name, timeout=None, cwd=None, env=None, append=False):
            calls.append((cmd, env))
            os.makedirs(os.path.join(folder, "bin"))
            open(os.path.join(folder, "bin", "FreeCAD.exe"), "w").close()
            return True
        self.ins.run = fake_run
        recipes_windows.freecad(self.ins)
        cmd, env = calls[0]
        self.assertEqual(cmd[1:], ["/S", "/CurrentUser", "/D=" + folder])
        self.assertEqual(env["__COMPAT_LAYER"], "RunAsInvoker")       # no error 740 for admin accounts
        self.assertIn("OK", self.ins.summary[-1])
        self.assertIn("FreeCAD.exe", self.cmd("freecad"))


class Folders(unittest.TestCase):

    def test_new_folder_is_marked_and_recorded(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        target = os.path.join(folder, "tools")
        for name, value in (("CONFIG_DIR", os.path.join(folder, "config")),
                            ("LOCATIONS_FILE", os.path.join(folder, "config", "locations"))):
            self.addCleanup(setattr, platforms, name, getattr(platforms, name))
            setattr(platforms, name, value)
        platforms.use_folder("install", target)
        platforms.use_folder("install", target)                    # recorded once
        self.assertTrue(os.path.isfile(os.path.join(target, platforms.MARKER)))
        with open(platforms.LOCATIONS_FILE) as f:
            self.assertEqual(f.read(), "install|%s\n" % target)


if __name__ == "__main__":
    unittest.main()
