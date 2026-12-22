import json
from dataclasses import dataclass, asdict
from typing import Self


@dataclass
class Job:
    """Информация о задаче facefusion.

        Attributes:
            photo_file_id: ID файла фото в чате
            video_file_id: ID файла видео в чате
            mode: Режим замены лиц
            chat_id: ID чата, куда нужно отправить видео
            message_id: ID сообщения, текст которого нужно редактировать
        """
    photo_file_id: str
    video_file_id: str
    mode: str
    chat_id: int
    message_id: int | None

    def to_json(self) -> str:
        """Возвращает Job в виде строки JSON"""
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, data: str) -> Self:
        """Возвращает объект класса Job на основе JSON"""
        json_dict = json.loads(data)
        return cls(**json_dict)