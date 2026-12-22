from unittest.mock import MagicMock, AsyncMock, call

import pytest

from worker import jobs


def test_create_job_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS_DIR", tmp_path)
    job_dir = jobs.create_job_dir()
    assert job_dir.is_dir()
    assert job_dir.parent == tmp_path


def test_clean_jobs_dir_removes_subdirs(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS_DIR", tmp_path)
    job1 = (tmp_path / "job1")
    job2 = (tmp_path / "job2")

    job1.mkdir()
    job2.mkdir()

    (job1 / "test1.txt").touch()
    (tmp_path / "test2.txt").touch()

    jobs.clean_jobs_dir()
    assert not job1.exists()
    assert not job2.exists()
    assert (tmp_path / "test2.txt").exists()


def test_clean_jobs_dir_missing_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS_DIR", (tmp_path / "missing_dir"))
    jobs.clean_jobs_dir()
    assert not (tmp_path / "missing_dir").exists()


@pytest.mark.asyncio
async def test_download_inputs(tmp_path):
    bot = MagicMock()
    bot.download = AsyncMock()
    photo_path, video_path = await jobs.download_inputs(bot, tmp_path,
                                                        photo_file_id="photo_1", video_file_id="video_2")

    assert photo_path == tmp_path / jobs.SOURCE_FILENAME
    assert video_path == tmp_path / jobs.TARGET_FILENAME

    assert bot.download.await_count == 2

    bot.download.assert_has_awaits([
        call("photo_1", destination=tmp_path / jobs.SOURCE_FILENAME),
        call("video_2", destination=tmp_path / jobs.TARGET_FILENAME),
    ])