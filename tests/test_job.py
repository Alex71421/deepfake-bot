import pytest

from shared.job import Job


@pytest.mark.parametrize(
    'job',
    [
        Job("photo_id", "video_id", "mode", 100, 200),
        Job("photo_id", "video_id", "mode", 100, None),
    ])
def test_job_to_json_and_back(job):
    job_json = job.to_json()
    converted_job = Job.from_json(job_json)

    assert job == converted_job
