"""Tests for nodes/fileops.py"""

import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

plugin_dir = Path(__file__).parent.parent
sys.path.insert(0, str(plugin_dir))

# 复用 test_nodes 中的 folder_paths mock，避免两个测试模块各自 mock 导致 nodes.utils 绑定错误对象
sys.path.insert(0, str(Path(__file__).parent))
from test_nodes import mock_folder_paths  # noqa: E402

from nodes import fileops
from nodes.fileops import FileOpError


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x")


class TestFileOps(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        mock_folder_paths._input_dir = self.root

    def tearDown(self):
        shutil.rmtree(self.root)
        mock_folder_paths._input_dir = None

    def p(self, *parts):
        return os.path.join(self.root, *parts)

    # ----- safe_resolve -----
    def test_safe_resolve_rejects_escape(self):
        for bad in ["../x.png", "a/../../x.png", "/etc/x.png", "C:/x.png",
                    "C:\\x.png", "a/b/c.png", ".trash/a.png", "", "a//b.png"]:
            with self.assertRaises(FileOpError, msg=bad):
                fileops.safe_resolve(bad, "file")

    def test_safe_resolve_folder_one_level_only(self):
        with self.assertRaises(FileOpError):
            fileops.safe_resolve("a/b", "folder")
        self.assertEqual(fileops.safe_resolve("a", "folder")[1], "a")

    def test_safe_resolve_backslash_normalized(self):
        self.assertEqual(fileops.safe_resolve("a\\b.png", "file")[1], "a/b.png")

    # ----- delete -----
    def test_delete_file_goes_to_trash(self):
        touch(self.p("a.png"))
        r = fileops.delete_items(["a.png"])
        self.assertEqual(r["deleted"], ["a.png"])
        self.assertFalse(os.path.exists(self.p("a.png")))
        self.assertEqual(len([x for x in os.listdir(self.p(".trash")) if not x.startswith(".")]), 1)

    def test_delete_same_name_twice_no_overwrite(self):
        for _ in range(2):
            touch(self.p("a.png"))
            fileops.delete_items(["a.png"])
        self.assertEqual(len([x for x in os.listdir(self.p(".trash")) if not x.startswith(".")]), 2)

    def test_delete_folder_with_contents(self):
        touch(self.p("g", "a.png"))
        touch(self.p("g", "note.txt"))
        r = fileops.delete_items(["g"])
        self.assertEqual(r["deleted"], ["g"])
        self.assertFalse(os.path.exists(self.p("g")))

    def test_delete_rejects_non_media_and_escape(self):
        touch(self.p("a.txt"))
        r = fileops.delete_items(["a.txt", "../evil.png"])
        self.assertEqual(r["deleted"], [])
        self.assertEqual(len(r["failed"]), 2)
        self.assertTrue(os.path.exists(self.p("a.txt")))

    def test_delete_missing_is_ok(self):
        self.assertEqual(fileops.delete_items(["nope.png"])["deleted"], ["nope.png"])

    # ----- mkdir / move -----
    def test_make_folder(self):
        self.assertEqual(fileops.make_folder("g"), "g")
        self.assertTrue(os.path.isdir(self.p("g")))
        with self.assertRaises(FileOpError):
            fileops.make_folder("g")
        with self.assertRaises(FileOpError):
            fileops.make_folder("a/b")
        with self.assertRaises(FileOpError):
            fileops.make_folder("..")

    def test_move_and_conflict_suffix(self):
        touch(self.p("a.png"))
        touch(self.p("g", "a.png"))
        r = fileops.move_files(["a.png"], "g")
        self.assertEqual(r["moved"], [{"from": "a.png", "to": "g/a (1).png"}])
        self.assertTrue(os.path.exists(self.p("g", "a (1).png")))
        self.assertTrue(os.path.exists(self.p("g", "a.png")))

    def test_move_back_to_root(self):
        touch(self.p("g", "a.png"))
        r = fileops.move_files(["g/a.png"], "")
        self.assertEqual(r["moved"], [{"from": "g/a.png", "to": "a.png"}])

    def test_move_to_missing_folder(self):
        touch(self.p("a.png"))
        with self.assertRaises(FileOpError):
            fileops.move_files(["a.png"], "nope")

    # ----- rename -----
    def test_rename_file(self):
        touch(self.p("g", "a.png"))
        self.assertEqual(fileops.rename_item("g/a.png", "b.png"), "g/b.png")
        self.assertTrue(os.path.exists(self.p("g", "b.png")))

    def test_rename_file_extension_locked(self):
        touch(self.p("a.png"))
        with self.assertRaises(FileOpError):
            fileops.rename_item("a.png", "a.jpg")

    def test_rename_target_exists(self):
        touch(self.p("a.png"))
        touch(self.p("b.png"))
        with self.assertRaises(FileOpError):
            fileops.rename_item("a.png", "b.png")

    def test_rename_case_only(self):
        touch(self.p("a.png"))
        self.assertEqual(fileops.rename_item("a.png", "A.png"), "A.png")
        self.assertIn("A.png", os.listdir(self.root))

    def test_rename_folder(self):
        touch(self.p("g", "a.png"))
        self.assertEqual(fileops.rename_item("g", "h"), "h")
        self.assertTrue(os.path.exists(self.p("h", "a.png")))

    def test_rename_illegal_names(self):
        touch(self.p("a.png"))
        for bad in ["b/c.png", "b\\c.png", "con.png", "b?.png", " b.png",
                    "b.png.", ".b.png", "", "..png"]:
            with self.assertRaises(FileOpError, msg=bad):
                fileops.rename_item("a.png", bad)

    def test_list_folders_skips_hidden(self):
        os.makedirs(self.p("g"))
        os.makedirs(self.p(".trash"))
        touch(self.p("a.png"))
        self.assertEqual(fileops.list_folders(), ["g"])


class TestTrash(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        mock_folder_paths._input_dir = self.root

    def tearDown(self):
        shutil.rmtree(self.root)
        mock_folder_paths._input_dir = None

    def p(self, *parts):
        return os.path.join(self.root, *parts)

    def names(self):
        return [e["name"] for e in fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"]]

    def test_delete_writes_index_and_restore_to_original(self):
        touch(self.p("g", "a.png"))
        fileops.delete_items(["g/a.png"])
        (entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"]
        self.assertEqual(entry["orig"], "g/a.png")
        self.assertEqual(entry["kind"], "file")
        shutil.rmtree(self.p("g"))  # 原文件夹被删，还原时应重建
        r = fileops.trash_restore([entry["name"]])
        self.assertEqual(r["restored"][0]["to"], "g/a.png")
        self.assertTrue(os.path.exists(self.p("g", "a.png")))
        self.assertEqual(self.names(), [])

    def test_restore_conflict_gets_suffix(self):
        touch(self.p("a.png"))
        fileops.delete_items(["a.png"])
        touch(self.p("a.png"))
        r = fileops.trash_restore(self.names())
        self.assertEqual(r["restored"][0]["to"], "a (1).png")
        self.assertTrue(os.path.exists(self.p("a.png")))
        self.assertTrue(os.path.exists(self.p("a (1).png")))

    def test_restore_folder(self):
        touch(self.p("g", "a.png"))
        fileops.delete_items(["g"])
        (entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"]
        self.assertEqual((entry["kind"], entry["orig"], entry["count"]), ("folder", "g", 1))
        fileops.trash_restore([entry["name"]])
        self.assertTrue(os.path.exists(self.p("g", "a.png")))

    def test_restore_without_index_goes_to_root(self):
        os.makedirs(self.p(".trash"))
        touch(self.p(".trash", "20260101-000000_old.png"))
        r = fileops.trash_restore(["20260101-000000_old.png"])
        self.assertEqual(r["restored"][0]["to"], "old.png")

    def test_corrupt_index_is_tolerated(self):
        touch(self.p("a.png"))
        fileops.delete_items(["a.png"])
        with open(self.p(".trash", ".index.json"), "w") as f:
            f.write("{not json")
        r = fileops.trash_restore(self.names())
        self.assertEqual(len(r["restored"]), 1)
        self.assertEqual(len(os.listdir(self.root)) - 1, 1)  # a.png + .trash

    def test_tampered_index_cannot_escape(self):
        touch(self.p("a.png"))
        fileops.delete_items(["a.png"])
        idx = self.p(".trash", ".index.json")
        name = self.names()[0]
        import json
        with open(idx, "w") as f:
            json.dump({name: {"orig": "../../evil.png", "kind": "file", "at": 1}}, f)
        r = fileops.trash_restore([name])
        self.assertEqual(len(r["restored"]), 1)
        self.assertFalse(os.path.exists(os.path.join(self.root, "..", "..", "evil.png")))
        self.assertTrue(os.path.exists(self.p("a.png")))

    def test_trash_names_reject_traversal(self):
        touch(self.p("secret.png"))
        for bad in ["../secret.png", "..", ".index.json", "a/b", "a\\b", "", "C:x"]:
            r = fileops.trash_restore([bad])
            self.assertEqual(r["restored"], [], msg=bad)
            r = fileops.trash_purge([bad])
            self.assertEqual(r["purged"], [], msg=bad)
        self.assertTrue(os.path.exists(self.p("secret.png")))

    def test_purge_selected_and_all(self):
        for n in ("a.png", "b.png", "c.png"):
            touch(self.p(n))
        fileops.delete_items(["a.png", "b.png", "c.png"])
        first = self.names()[0]
        self.assertEqual(fileops.trash_purge([first])["purged"], [first])
        self.assertEqual(len(self.names()), 2)
        fileops.trash_purge(None)
        self.assertEqual(self.names(), [])
        self.assertTrue(os.path.exists(self.p(".trash")))

    def test_list_filters_by_type_and_totals(self):
        touch(self.p("a.png"))
        touch(self.p("v.mp4"))
        fileops.delete_items(["a.png", "v.mp4"])
        r = fileops.trash_list(fileops.SUPPORTED_IMAGE_FORMATS)
        self.assertEqual(len(r["entries"]), 1)
        self.assertEqual(r["total_count"], 2)
        self.assertEqual(r["total_size"], 2)

    def test_list_empty_when_no_trash(self):
        r = fileops.trash_list(fileops.ALL_MEDIA_FORMATS)
        self.assertEqual(r["entries"], [])


class TestTrashTypeCounts(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        mock_folder_paths._input_dir = self.root

    def tearDown(self):
        shutil.rmtree(self.root)
        mock_folder_paths._input_dir = None

    def test_entries_carry_image_and_video_counts(self):
        touch(os.path.join(self.root, "a.png"))
        touch(os.path.join(self.root, "v.mp4"))
        touch(os.path.join(self.root, "g", "b.jpg"))
        touch(os.path.join(self.root, "g", "c.png"))
        touch(os.path.join(self.root, "g", "w.webm"))
        fileops.delete_items(["a.png", "v.mp4", "g"])
        r = fileops.trash_list(fileops.ALL_MEDIA_FORMATS)
        self.assertEqual(r["total_count"], 3)
        by_orig = {e["orig"]: e for e in r["entries"]}
        self.assertEqual((by_orig["a.png"]["images"], by_orig["a.png"]["videos"]), (1, 0))
        self.assertEqual((by_orig["v.mp4"]["images"], by_orig["v.mp4"]["videos"]), (0, 1))
        self.assertEqual((by_orig["g"]["images"], by_orig["g"]["videos"], by_orig["g"]["count"]), (2, 1, 3))
        # 展示条目数 == 总数，不再被类型过滤
        self.assertEqual(len(r["entries"]), r["total_count"])


class TestInputMtimes(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        mock_folder_paths._input_dir = self.root

    def tearDown(self):
        shutil.rmtree(self.root)
        mock_folder_paths._input_dir = None

    def test_mtimes_cover_root_and_subfolder_and_match_listing(self):
        from nodes.utils import input_mtimes, iter_input_files
        for rel, t in (("a.png", 1000), ("g/b.png", 2000)):
            p = os.path.join(self.root, *rel.split("/"))
            touch(p)
            os.utime(p, (t, t))
        touch(os.path.join(self.root, ".trash", "x.png"))
        self.assertEqual(input_mtimes(), {"a.png": 1000, "g/b.png": 2000})
        self.assertEqual(sorted(iter_input_files()), ["a.png", "g/b.png"])


class TestOutputArea(unittest.TestCase):
    """output 目录：只支持删除与回收站管理，多级子目录，独立回收站。"""

    def setUp(self):
        self.inp = tempfile.mkdtemp()
        self.out = tempfile.mkdtemp()
        mock_folder_paths._input_dir = self.inp
        mock_folder_paths.get_output_directory = lambda: self.out

    def tearDown(self):
        shutil.rmtree(self.inp)
        shutil.rmtree(self.out)
        mock_folder_paths._input_dir = None
        del mock_folder_paths.get_output_directory

    def o(self, *parts):
        return os.path.join(self.out, *parts)

    def test_delete_nested_goes_to_output_trash_only(self):
        touch(self.o("2026-01-01", "x", "a.png"))
        touch(os.path.join(self.inp, "keep.png"))
        r = fileops.delete_items(["2026-01-01/x/a.png"], "output")
        self.assertEqual(r["deleted"], ["2026-01-01/x/a.png"])
        self.assertFalse(os.path.exists(self.o("2026-01-01", "x", "a.png")))
        (entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"]
        self.assertEqual(entry["orig"], "2026-01-01/x/a.png")
        # input 的回收站互不影响
        self.assertEqual(fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"], [])
        self.assertFalse(os.path.exists(os.path.join(self.inp, ".trash")))
        # 回收站内容不会出现在 output 列表里
        self.assertEqual(fileops.list_output(fileops.ALL_MEDIA_FORMATS)["total"], 0)

    def test_restore_recreates_nested_dirs(self):
        touch(self.o("d1", "d2", "a.png"))
        fileops.delete_items(["d1/d2/a.png"], "output")
        shutil.rmtree(self.o("d1"))
        (entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"]
        r = fileops.trash_restore([entry["name"]], "output")
        self.assertEqual(r["restored"][0]["to"], "d1/d2/a.png")
        self.assertTrue(os.path.exists(self.o("d1", "d2", "a.png")))
        self.assertEqual(fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"], [])

    def test_restore_conflict_suffix(self):
        touch(self.o("a.png"))
        fileops.delete_items(["a.png"], "output")
        touch(self.o("a.png"))
        (entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"]
        r = fileops.trash_restore([entry["name"]], "output")
        self.assertEqual(r["restored"][0]["to"], "a (1).png")

    def test_purge_selected_and_all(self):
        for n in ("a.png", "b.png"):
            touch(self.o(n))
        fileops.delete_items(["a.png", "b.png"], "output")
        names = [e["name"] for e in fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"]]
        self.assertEqual(fileops.trash_purge([names[0]], "output")["purged"], [names[0]])
        fileops.trash_purge(None, "output")
        self.assertEqual(fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"], [])

    def test_rejects_bad_paths_and_non_files(self):
        touch(self.o("a.txt"))
        os.makedirs(self.o("dir.png"))
        touch(os.path.join(self.inp, "secret.png"))
        bad = ["../secret.png", "../../x.png", "/abs.png", "C:/x.png", ".trash/a.png",
               "a//b.png", "a.txt", "dir.png", ""]
        r = fileops.delete_items(bad, "output")
        self.assertEqual(r["deleted"], [])
        self.assertEqual(len(r["failed"]), len(bad))
        self.assertTrue(os.path.exists(self.o("a.txt")))
        self.assertTrue(os.path.isdir(self.o("dir.png")))
        self.assertTrue(os.path.exists(os.path.join(self.inp, "secret.png")))

    def test_folder_entry_ops_not_supported_for_output(self):
        with self.assertRaises(FileOpError):
            fileops.trash_list(fileops.ALL_MEDIA_FORMATS, "x", "output")
        with self.assertRaises(FileOpError):
            fileops.trash_restore_in("x", ["a.png"], "output")
        with self.assertRaises(FileOpError):
            fileops.trash_purge_in("x", ["a.png"], "output")

    def test_invalid_area(self):
        with self.assertRaises(FileOpError):
            fileops.area_root("temp")
        with self.assertRaises(FileOpError):
            fileops.safe_resolve("a.png", "folder", "output")

    def test_tampered_output_index_cannot_escape(self):
        import json
        touch(self.o("a.png"))
        fileops.delete_items(["a.png"], "output")
        (entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS, None, "output")["entries"]
        with open(self.o(".trash", ".index.json"), "w") as f:
            json.dump({entry["name"]: {"orig": "../../evil.png", "kind": "file", "at": 1}}, f)
        r = fileops.trash_restore([entry["name"]], "output")
        self.assertEqual(len(r["restored"]), 1)
        self.assertTrue(os.path.exists(self.o("a.png")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "..", "..", "evil.png")))


class TestListOutput(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp()
        mock_folder_paths.get_output_directory = lambda: self.out

    def tearDown(self):
        shutil.rmtree(self.out)
        del mock_folder_paths.get_output_directory

    def mk(self, rel, mtime):
        p = os.path.join(self.out, *rel.split("/"))
        touch(p)
        os.utime(p, (mtime, mtime))

    def test_newest_first_recursive_and_type_filter(self):
        self.mk("old.png", 1000)
        self.mk("2026-01-01/new.png", 3000)
        self.mk("2026-01-01/deep/mid.jpg", 2000)
        self.mk("clip.mp4", 4000)
        r = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS)
        self.assertEqual([f["path"] for f in r["files"]],
                         ["2026-01-01/new.png", "2026-01-01/deep/mid.jpg", "old.png"])
        self.assertEqual(r["total"], 3)
        r = fileops.list_output(fileops.SUPPORTED_VIDEO_FORMATS)
        self.assertEqual([f["path"] for f in r["files"]], ["clip.mp4"])

    def test_paging(self):
        for i in range(5):
            self.mk("f%d.png" % i, 1000 + i)
        r1 = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS, "", 0, 2)
        r2 = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS, "", 2, 2)
        r3 = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS, "", 4, 2)
        self.assertEqual([f["path"] for f in r1["files"]], ["f4.png", "f3.png"])
        self.assertEqual([f["path"] for f in r2["files"]], ["f2.png", "f1.png"])
        self.assertEqual([f["path"] for f in r3["files"]], ["f0.png"])
        self.assertEqual(r1["total"], 5)

    def test_query_matches_path_case_insensitive(self):
        self.mk("Cats/a.png", 1000)
        self.mk("dogs/b.png", 2000)
        r = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS, "CAT")
        self.assertEqual([f["path"] for f in r["files"]], ["Cats/a.png"])
        self.assertEqual(r["total"], 1)

    def test_hidden_skipped(self):
        self.mk(".hidden/a.png", 1000)
        self.mk(".b.png", 1000)
        self.mk("c.png", 1000)
        r = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS)
        self.assertEqual([f["path"] for f in r["files"]], ["c.png"])

    def test_symlink_dir_not_followed(self):
        outside = tempfile.mkdtemp()
        try:
            touch(os.path.join(outside, "secret.png"))
            try:
                os.symlink(outside, os.path.join(self.out, "link"), target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink not permitted")
            self.mk("ok.png", 1000)
            r = fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS)
            self.assertEqual([f["path"] for f in r["files"]], ["ok.png"])
        finally:
            shutil.rmtree(outside)

    def test_missing_output_dir_raises(self):
        mock_folder_paths.get_output_directory = lambda: os.path.join(self.out, "nope")
        with self.assertRaises(FileOpError):
            fileops.list_output(fileops.SUPPORTED_IMAGE_FORMATS)


class TestTrashFolderEntry(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        mock_folder_paths._input_dir = self.root
        touch(os.path.join(self.root, "g", "a.png"))
        touch(os.path.join(self.root, "g", "b.png"))
        touch(os.path.join(self.root, "g", "v.mp4"))
        fileops.delete_items(["g"])
        (self.entry,) = fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"]
        self.name = self.entry["name"]

    def tearDown(self):
        shutil.rmtree(self.root)
        mock_folder_paths._input_dir = None

    def p(self, *parts):
        return os.path.join(self.root, *parts)

    def test_list_inner_filters_by_type(self):
        r = fileops.trash_list(fileops.SUPPORTED_IMAGE_FORMATS, self.name)
        self.assertEqual([e["name"] for e in r["entries"]], ["a.png", "b.png"])
        self.assertEqual(r["orig"], "g")

    def test_list_inner_rejects_bad_names(self):
        for bad in ["../x", "..", ".index.json", "a/b", "", "nope"]:
            with self.assertRaises(FileOpError, msg=bad):
                fileops.trash_list(fileops.ALL_MEDIA_FORMATS, bad)

    def test_restore_one_file_keeps_entry(self):
        r = fileops.trash_restore_in(self.name, ["a.png"])
        self.assertEqual(r["restored"], [{"name": "a.png", "to": "g/a.png"}])
        self.assertFalse(r["folder_removed"])
        self.assertTrue(os.path.exists(self.p("g", "a.png")))
        inner = fileops.trash_list(fileops.ALL_MEDIA_FORMATS, self.name)["entries"]
        self.assertEqual(sorted(e["name"] for e in inner), ["b.png", "v.mp4"])

    def test_restore_all_removes_empty_entry_and_index(self):
        r = fileops.trash_restore_in(self.name, ["a.png", "b.png", "v.mp4"])
        self.assertTrue(r["folder_removed"])
        self.assertEqual(fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"], [])
        import json
        with open(self.p(".trash", ".index.json")) as f:
            self.assertEqual(json.load(f), {})

    def test_restore_conflict_suffix(self):
        touch(self.p("g", "a.png"))
        r = fileops.trash_restore_in(self.name, ["a.png"])
        self.assertEqual(r["restored"][0]["to"], "g/a (1).png")

    def test_restore_rejects_traversal(self):
        touch(self.p("secret.png"))
        r = fileops.trash_restore_in(self.name, ["../../secret.png", "a/b.png", ".x.png", "c.txt"])
        self.assertEqual(r["restored"], [])
        self.assertEqual(len(r["failed"]), 4)
        self.assertTrue(os.path.exists(self.p("secret.png")))

    def test_purge_one_and_all(self):
        r = fileops.trash_purge_in(self.name, ["a.png"])
        self.assertEqual(r["purged"], ["a.png"])
        self.assertFalse(r["folder_removed"])
        r = fileops.trash_purge_in(self.name, ["b.png", "v.mp4"])
        self.assertTrue(r["folder_removed"])
        self.assertEqual(fileops.trash_list(fileops.ALL_MEDIA_FORMATS)["entries"], [])

    def test_purge_missing_file_fails_cleanly(self):
        r = fileops.trash_purge_in(self.name, ["zzz.png"])
        self.assertEqual(r["purged"], [])
        self.assertEqual(len(r["failed"]), 1)


if __name__ == "__main__":
    unittest.main()
