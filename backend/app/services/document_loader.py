from __future__ import annotations
"""
文档解析与分块服务
支持格式：PDF、Word (.docx)、Excel (.xlsx)、PPT (.pptx)、TXT、Markdown
"""
import io
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator
from loguru import logger
from app.config import get_settings

# WPS/Word COM 不是线程安全的，同一时间只允许一个线程执行 COM 转换
_doc_com_lock = threading.Lock()

settings = get_settings()


@dataclass
class TextChunk:
    """一个文本切片"""
    content: str
    chunk_index: int
    source_filename: str
    metadata: dict = field(default_factory=dict)


class DocumentLoader:
    """文档解析器：读取文件并返回原始文本"""

    SUPPORTED_TYPES = {".pdf", ".doc", ".docx", ".xlsx", ".xls", ".pptx", ".txt", ".md", ".markdown"}

    @staticmethod
    def load(file_path: str | Path) -> str:
        """
        根据文件扩展名自动选择解析器，返回纯文本内容。
        :raises ValueError: 不支持的文件类型
        :raises RuntimeError: 解析过程中出现错误
        """
        path = Path(file_path)
        ext = path.suffix.lower()

        if ext not in DocumentLoader.SUPPORTED_TYPES:
            raise ValueError(f"不支持的文件类型：{ext}")

        try:
            if ext == ".pdf":
                return DocumentLoader._load_pdf(path)
            elif ext == ".doc":
                return DocumentLoader._load_doc(path)
            elif ext == ".docx":
                return DocumentLoader._load_docx(path)
            elif ext in (".xlsx", ".xls"):
                return DocumentLoader._load_excel(path)
            elif ext == ".pptx":
                return DocumentLoader._load_pptx(path)
            elif ext in (".txt", ".md", ".markdown"):
                return DocumentLoader._load_text(path)
        except Exception as e:
            raise RuntimeError(f"解析文件 {path.name} 失败：{e}") from e

        return ""

    @staticmethod
    def _load_pdf(path: Path) -> str:
        """使用 pdfplumber 解析 PDF；若为扫描件（无可提取文字）则自动 OCR"""
        import pdfplumber
        texts = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    texts.append(text)
        result = "\n\n".join(texts)

        # 文字过少（< 50 字符）视为扫描件，启用 OCR
        if len(result.strip()) < 50:
            logger.info(f"检测到扫描件，启用 OCR：{path.name}")
            return DocumentLoader._ocr_pdf(path)
        return result

    @staticmethod
    def _ocr_pdf(path: Path) -> str:
        """用 easyocr + PyMuPDF 对扫描件 PDF 做 OCR（支持中英文）"""
        try:
            import ssl
            import fitz  # PyMuPDF
            import easyocr
            import numpy as np

            # 企业网络可能拦截 HTTPS 导致证书验证失败，绕过以允许模型下载
            ssl._create_default_https_context = ssl._create_unverified_context

            # easyocr.Reader 首次调用会下载模型（~100 MB），之后缓存复用
            reader = easyocr.Reader(["ch_sim", "en"], gpu=False, verbose=False)
            texts = []
            doc = fitz.open(str(path))
            total = len(doc)
            logger.info(f"OCR 开始：{path.name}，共 {total} 页")
            for page_num in range(total):
                page = doc.load_page(page_num)
                # 放大 2 倍提升 OCR 精度
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                img_array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                    pix.height, pix.width, pix.n
                )
                # easyocr 需要 RGB，PyMuPDF 默认输出 RGB/RGBA
                if pix.n == 4:
                    img_array = img_array[:, :, :3]
                results = reader.readtext(img_array, detail=0, paragraph=True)
                if results:
                    texts.append("\n".join(results))
                logger.info(f"OCR 进度：{path.name} 第 {page_num + 1}/{total} 页完成")
            doc.close()
            logger.info(f"OCR 完成：{path.name}，共识别 {len(texts)} 页有效文字")
            return "\n\n".join(texts)
        except ImportError as e:
            logger.error(f"OCR 依赖缺失：{e}")
            return ""
        except Exception as e:
            logger.error(f"OCR 失败：{path.name}：{e}")
            return ""

    @staticmethod
    def _load_doc(path: Path) -> str:
        """解析旧版 .doc 文件（Word 97-2003 二进制格式）
        尝试顺序：LibreOffice 无界面转换 → win32com/Word COM → 报错提示
        """
        import tempfile, os, subprocess

        abs_path = str(path.resolve())

        # 方案一：LibreOffice 无界面模式（免费，跨平台）
        soffice_candidates = [
            "soffice",
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ]
        for soffice in soffice_candidates:
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    result = subprocess.run(
                        [soffice, "--headless", "--convert-to", "docx",
                         "--outdir", tmpdir, abs_path],
                        capture_output=True, timeout=60,
                    )
                    if result.returncode == 0:
                        docx_out = Path(tmpdir) / (path.stem + ".docx")
                        if docx_out.exists():
                            logger.info(f".doc → .docx 转换成功（LibreOffice）")
                            return DocumentLoader._load_docx(docx_out)
            except FileNotFoundError:
                continue  # soffice 不在此路径，试下一个
            except Exception as e:
                logger.warning(f"LibreOffice 转换失败（{e}）")
                break

        # 方案二：win32com 调用本机 Office（支持 WPS 和 Microsoft Word）
        # COM 不是线程安全的，加全局锁保证同一时间只有一个线程执行此段
        com_apps = [
            ("KWps.Application", "WPS Writer"),   # WPS Office
            ("KWPS.Application", "WPS Office"),    # WPS 备用 ProgID
            ("Word.Application", "Microsoft Word"),
        ]
        try:
            import win32com.client
            import pythoncom
            with _doc_com_lock:
                # 每个线程进入 COM 前必须初始化，否则后台线程调用直接失败
                pythoncom.CoInitialize()
                try:
                    for prog_id, app_name in com_apps:
                        app = None
                        doc_obj = None
                        tmp_path = None
                        try:
                            app = win32com.client.Dispatch(prog_id)
                            app.Visible = False
                            doc_obj = app.Documents.Open(abs_path)
                            with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
                                tmp_path = tmp.name
                            doc_obj.SaveAs2(tmp_path, FileFormat=16)
                            doc_obj.Close(False)
                            doc_obj = None
                            app.Quit()
                            app = None
                            text = DocumentLoader._load_docx(Path(tmp_path))
                            os.unlink(tmp_path)
                            logger.info(f".doc → .docx 转换成功（{app_name} COM）")
                            return text
                        except Exception as e:
                            logger.warning(f"{app_name} COM 失败（{e}），尝试下一个")
                            try:
                                if doc_obj is not None:
                                    doc_obj.Close(False)
                            except Exception:
                                pass
                            try:
                                if app is not None:
                                    app.Quit()
                            except Exception:
                                pass
                            if tmp_path and os.path.exists(tmp_path):
                                os.unlink(tmp_path)
                            continue
                finally:
                    pythoncom.CoUninitialize()
        except ImportError:
            logger.warning("pywin32 未安装，跳过 Office COM 方案")

        raise RuntimeError(
            ".doc 格式需要 LibreOffice 或 Microsoft Word 才能解析。"
            "请安装 LibreOffice（免费）后重试，或将文件另存为 .docx 格式上传。"
        )

    @staticmethod
    def _load_docx(path: Path) -> str:
        """使用 python-docx 解析 Word 文档"""
        from docx import Document
        doc = Document(str(path))
        paragraphs = [para.text for para in doc.paragraphs if para.text.strip()]
        # 同时提取表格内容
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    paragraphs.append(row_text)
        return "\n\n".join(paragraphs)

    @staticmethod
    def _load_excel(path: Path) -> str:
        """使用 openpyxl 解析 Excel，逐 Sheet 转为文本"""
        import openpyxl
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        all_sheets = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_text = []
            for row in ws.iter_rows(values_only=True):
                row_str = " | ".join(str(v) for v in row if v is not None)
                if row_str.strip():
                    rows_text.append(row_str)
            if rows_text:
                all_sheets.append(f"[Sheet: {sheet_name}]\n" + "\n".join(rows_text))
        wb.close()
        return "\n\n".join(all_sheets)

    @staticmethod
    def _load_pptx(path: Path) -> str:
        """使用 python-pptx 解析 PowerPoint"""
        from pptx import Presentation
        prs = Presentation(str(path))
        slides_text = []
        for i, slide in enumerate(prs.slides, start=1):
            texts = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    texts.append(shape.text.strip())
            if texts:
                slides_text.append(f"[Slide {i}]\n" + "\n".join(texts))
        return "\n\n".join(slides_text)

    @staticmethod
    def _load_text(path: Path) -> str:
        """读取纯文本 / Markdown 文件"""
        for encoding in ("utf-8", "gbk", "gb2312", "utf-16"):
            try:
                return path.read_text(encoding=encoding)
            except (UnicodeDecodeError, LookupError):
                continue
        raise RuntimeError(f"无法识别文件编码：{path.name}")


class TextSplitter:
    """
    文本分块器
    策略：按段落优先，再按句子，确保每块不超过 chunk_size，相邻块有 overlap 重叠
    """

    def __init__(self, chunk_size: int | None = None, overlap: int | None = None):
        self.chunk_size = chunk_size or settings.chunk_size
        self.overlap = overlap or settings.chunk_overlap

    def split(self, text: str, source_filename: str = "") -> list[TextChunk]:
        """将长文本切分为多个 TextChunk"""
        if not text.strip():
            return []

        # 清理多余空白
        text = re.sub(r"\n{3,}", "\n\n", text.strip())

        sentences = self._split_to_sentences(text)
        chunks = list(self._merge_sentences(sentences))

        return [
            TextChunk(
                content=chunk,
                chunk_index=i,
                source_filename=source_filename,
            )
            for i, chunk in enumerate(chunks)
        ]

    @staticmethod
    def _split_to_sentences(text: str) -> list[str]:
        """按中英文句号、换行等分句"""
        pattern = r"(?<=[。！？\.!\?])\s*|\n+"
        parts = re.split(pattern, text)
        return [p.strip() for p in parts if p.strip()]

    def _merge_sentences(self, sentences: list[str]) -> Iterator[str]:
        """将句子合并为不超过 chunk_size 的块，保留 overlap"""
        buffer: list[str] = []
        current_len = 0

        for sent in sentences:
            sent_len = len(sent)
            if current_len + sent_len > self.chunk_size and buffer:
                yield " ".join(buffer)
                # 保留末尾 overlap 字符的内容作为下一块开头
                overlap_text = " ".join(buffer)[-self.overlap:]
                buffer = [overlap_text, sent] if overlap_text else [sent]
                current_len = len(overlap_text) + sent_len
            else:
                buffer.append(sent)
                current_len += sent_len

        if buffer:
            yield " ".join(buffer)


def process_document(file_path: str | Path, source_filename: str) -> list[TextChunk]:
    """
    端到端文档处理：解析 + 分块
    :returns: TextChunk 列表（可直接写入向量库）
    """
    logger.info(f"开始处理文档：{source_filename}")
    raw_text = DocumentLoader.load(file_path)
    if not raw_text.strip():
        logger.warning(f"文档 {source_filename} 解析后内容为空")
        return []
    splitter = TextSplitter()
    chunks = splitter.split(raw_text, source_filename=source_filename)
    logger.info(f"文档 {source_filename} 解析完成，共 {len(chunks)} 个切片")
    return chunks
