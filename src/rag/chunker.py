import re
from dataclasses import dataclass, field
from typing import List


@dataclass
class Chunk:
    content: str
    title: str | None = None
    chunk_index: int = 0


class DocumentChunker:
    """Markdown文档智能分片"""

    def __init__(self, max_size: int = 800, overlap: int = 100):
        self.max_size = max_size
        self.overlap = overlap

    def chunk(self, content: str) -> List[Chunk]:
        if not content or not content.strip():
            return []

        # 1. 按 Markdown 标题分割
        sections = self._split_by_headings(content)

        # 2. 每个 section 再按最大长度分片
        chunks = []
        for section in sections:
            section_chunks = self._chunk_section(section)
            chunks.extend(section_chunks)

        # 3. 重新编号
        for i, c in enumerate(chunks):
            c.chunk_index = i

        return chunks

    def _split_by_headings(self, content: str) -> List[dict]:
        """按 # 标题分割文档"""
        sections = []
        pattern = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)
        matches = list(pattern.finditer(content))

        if not matches:
            sections.append({"title": None, "content": content.strip()})
            return sections

        for i, m in enumerate(matches):
            start = m.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            body = content[start:end].strip()
            if body:
                sections.append({"title": m.group(2).strip(), "content": body})

        return sections

    def _chunk_section(self, section: dict) -> List[Chunk]:
        """对单个章节按最大长度分片，带重叠"""
        content = section["content"]
        title = section["title"]
        chunks = []

        if len(content) <= self.max_size:
            chunks.append(Chunk(content=content, title=title))
            return chunks

        # 按段落切分
        paragraphs = content.split("\n\n")
        current = ""
        for para in paragraphs:
            if current and len(current) + len(para) > self.max_size:
                chunks.append(Chunk(content=current.strip(), title=title))
                # 重叠：取当前chunk末尾一段作为下一个chunk开头
                overlap_text = current[-self.overlap:] if len(current) > self.overlap else current
                current = overlap_text + "\n\n" + para
            else:
                current += ("\n\n" if current else "") + para

        if current.strip():
            chunks.append(Chunk(content=current.strip(), title=title))

        return chunks
