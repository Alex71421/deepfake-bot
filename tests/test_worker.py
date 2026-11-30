import re

import pytest

from worker.swap import parse_progress, get_output_name, run_facefusion


@pytest.mark.parametrize(
    "output, expected",
    [
        ("processing: 0%", ("processing", 0)),
        ("processing: 45%", ("processing", 45)),
        ("FaceFusion started", None),
    ]
)
def test_parse_progress(output, expected):
    result = parse_progress(output)
    assert result == expected


def test_get_output_name_empty(tmp_path):
    assert tmp_path / "result_1.mp4" == get_output_name(tmp_path)


def test_get_output_name_first_exists(tmp_path):
    (tmp_path / "result_1.mp4").touch()
    assert tmp_path / "result_2.mp4" == get_output_name(tmp_path)


def test_get_output_name_second_exists(tmp_path):
    (tmp_path / "result_1.mp4").touch()
    (tmp_path / "result_2.mp4").touch()
    assert tmp_path / "result_3.mp4" == get_output_name(tmp_path)


@pytest.mark.asyncio
async def test_run_facefusion_missing_source(tmp_path):
    source = tmp_path / "photo.jpg"
    target = tmp_path / "video.mp4"
    output = tmp_path / "result.mp4"
    with pytest.raises(FileNotFoundError, match=re.escape(f"файл не найден: {source}")):
        await run_facefusion(source, target, output)


@pytest.mark.asyncio
async def test_run_facefusion_missing_target(tmp_path):
    source = tmp_path / "photo.jpg"
    target = tmp_path / "video.mp4"
    output = tmp_path / "result.mp4"
    source.touch()
    with pytest.raises(FileNotFoundError, match=re.escape(f"файл не найден: {target}")):
        await run_facefusion(source, target, output)
