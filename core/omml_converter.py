import os
import re
import logging
from typing import Optional, List
from lxml import etree
import latex2mathml.converter

try:
    import mathml2omml
    HAS_MATHML2OMML = True
except ImportError:
    mathml2omml = None
    HAS_MATHML2OMML = False

logger = logging.getLogger("OMMLConverter")


class OMMLConverter:
    _initialized = False
    _transform = None
    _xslt_found = False
    UNIT_NAMES = r'm|cm|dm|mm|km|km/h|km/giờ|km/phút|m/giây|m/phút|g|kg|g/cm|inch|giây|giờ|phút|lần|đồng|đồng/kg|mét|ha|s|h'
    UNIT_PATTERN = rf'(?:{UNIT_NAMES}|\(\s*(?:{UNIT_NAMES})\s*\))'
    MATHML_NS = "http://www.w3.org/1998/Math/MathML"
    OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"

    # Known accent characters that should be rendered as true accents (m:acc) instead of upper limits (m:limUpp)
    ACCENT_CHARS = {
        '^', '\u005E', '\u0302', '\u02C6', '\u02D8',  # hat / circumflex / widehat / breve
        '\u2192', '\u2190', '\u2194', '\u20D7',       # vector / arrows
        '~', '\u007E', '\u0303', '\u02DC',            # tilde / widetilde
        '\u00AF', '\u0304', '\u2015',                 # bar / overline
        '\u02D9', '\u0307', '\u00A8', '\u0308',       # dot / ddot
        '\u2312', '\u2322',                           # arc / frown
    }

    @classmethod
    def _discover_office_xsl_paths(cls) -> List[str]:
        candidates = []
        # 1. Tìm động từ Windows Registry (hỗ trợ cài Office ổ D:\, E:\, ClickToRun 365/2021/2024)
        if os.name == "nt":
            try:
                import winreg
                reg_queries = [
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Office\ClickToRun\Configuration", "InstallationPath"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Office\ClickToRun\Configuration", "InstallationPath"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe", "Path"),
                ]
                for root_key, subkey, val_name in reg_queries:
                    try:
                        with winreg.OpenKey(root_key, subkey) as key:
                            val, _ = winreg.QueryValueEx(key, val_name)
                            if val and isinstance(val, str):
                                base = val.strip().strip('"')
                                candidates.extend([
                                    os.path.join(base, "MML2OMML.XSL"),
                                    os.path.join(base, "Root", "Office16", "MML2OMML.XSL"),
                                    os.path.join(base, "Office16", "MML2OMML.XSL"),
                                    os.path.join(base, "Root", "Office17", "MML2OMML.XSL"),
                                ])
                    except OSError:
                        pass
            except Exception:
                pass

        # 2. Các đường dẫn phổ biến qua biến môi trường ProgramFiles
        prog_dirs = [
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
            r"C:\Program Files",
            r"C:\Program Files (x86)",
            r"D:\Program Files",
            r"D:\Program Files (x86)",
        ]
        rel_office_paths = [
            r"Microsoft Office\Root\Office16\MML2OMML.XSL",
            r"Microsoft Office\Office16\MML2OMML.XSL",
            r"Microsoft Office\Root\Office17\MML2OMML.XSL",
            r"Microsoft Office\Office17\MML2OMML.XSL",
            r"Microsoft Office\Office15\MML2OMML.XSL",
        ]
        for pd in prog_dirs:
            if pd:
                for rel in rel_office_paths:
                    candidates.append(os.path.join(pd, rel))

        return candidates

    @classmethod
    def _init_xslt(cls):
        if cls._initialized:
            return
        cls._initialized = True

        xslt_path = None
        for p in cls._discover_office_xsl_paths():
            if os.path.exists(p):
                xslt_path = p
                break

        if xslt_path:
            try:
                xslt_doc = etree.parse(xslt_path)
                cls._transform = etree.XSLT(xslt_doc)
                cls._xslt_found = True
                logger.info(f"Đã nạp bộ chuyển đổi Office XSLT tại: {xslt_path}")
                return
            except Exception as e:
                logger.warning(f"Lỗi khi nạp XSLT từ {xslt_path}: {e}")

        cls._xslt_found = False
        if HAS_MATHML2OMML:
            logger.info("Máy chưa cài Microsoft Office chuẩn -> Tự động dùng bộ chuyển đổi mathml2omml thuần Python.")
        else:
            logger.warning("Không tìm thấy MML2OMML.XSL và chưa cài mathml2omml.")

    @classmethod
    def _enhance_mathml_accents(cls, doc: etree._Element):
        """
        Ensures accents like widehat, vec, tilde, bar in MathML have accent="true"
        so MML2OMML.XSL generates native Word math accents (<m:acc>) with proper
        horizontal stretching instead of detached upper limits (<m:limUpp>).
        """
        for mover in doc.iter(f"{{{cls.MATHML_NS}}}mover"):
            children = list(mover)
            if len(children) >= 2:
                second = children[1]
                txt = (second.text or "").strip()
                if txt in cls.ACCENT_CHARS or (second.tag.endswith('mo') and txt in ('^', '\u005E')):
                    mover.set("accent", "true")

    @classmethod
    def _enhance_omml_accents(cls, root: etree._Element):
        """
        Post-processes OMML tree to convert any remaining <m:limUpp> with accent
        characters (like '^' or '→') into native <m:acc> elements with proper
        combining accents (U+0302 for hat, U+20D7 for arrow).
        """
        for lim_upp in list(root.iter(f"{{{cls.OMML_NS}}}limUpp")):
            lim = lim_upp.find(f"{{{cls.OMML_NS}}}lim")
            base_e = lim_upp.find(f"{{{cls.OMML_NS}}}e")
            if lim is not None and base_e is not None:
                lim_text = "".join(lim.itertext()).strip()
                if lim_text in ('^', '\u005E', '\u0302', '\u02C6'):
                    acc = etree.Element(f"{{{cls.OMML_NS}}}acc")
                    acc_pr = etree.SubElement(acc, f"{{{cls.OMML_NS}}}accPr")
                    etree.SubElement(acc_pr, f"{{{cls.OMML_NS}}}chr", {f"{{{cls.OMML_NS}}}val": "\u0302"})
                    acc.append(base_e)
                    parent = lim_upp.getparent()
                    if parent is not None:
                        idx = parent.index(lim_upp)
                        parent.insert(idx, acc)
                        parent.remove(lim_upp)
                elif lim_text in ('\u2192', '->', '\u20D7'):
                    acc = etree.Element(f"{{{cls.OMML_NS}}}acc")
                    acc_pr = etree.SubElement(acc, f"{{{cls.OMML_NS}}}accPr")
                    etree.SubElement(acc_pr, f"{{{cls.OMML_NS}}}chr", {f"{{{cls.OMML_NS}}}val": "\u20D7"})
                    acc.append(base_e)
                    parent = lim_upp.getparent()
                    if parent is not None:
                        idx = parent.index(lim_upp)
                        parent.insert(idx, acc)
                        parent.remove(lim_upp)

    @classmethod
    def _convert_mathml_fallback(cls, mathml_str: str) -> Optional[etree._Element]:
        """Fallback thuần Python chuyển MathML -> OMML khi máy đích không có MS Office."""
        if not HAS_MATHML2OMML or mathml2omml is None:
            return None
        omml_xml = mathml2omml.convert(mathml_str)
        if not omml_xml:
            return None
        # Vá lỗi đóng thẻ của thư viện mathml2omml trên các công thức \overrightarrow, \overline, \overbrace
        omml_xml = omml_xml.replace("</m:groupChr><m:e>", "</m:groupChrPr><m:e>")
        omml_xml = omml_xml.replace("</groupChr><e>", "</groupChrPr><e>")
        if "xmlns:m=" not in omml_xml:
            omml_xml = omml_xml.replace("<m:oMath>", f'<m:oMath xmlns:m="{cls.OMML_NS}">', 1)
            omml_xml = omml_xml.replace("<oMath>", f'<oMath xmlns="{cls.OMML_NS}">', 1)
        root = etree.fromstring(omml_xml.encode("utf-8"))
        cls._enhance_omml_accents(root)
        return root

    @classmethod
    def latex_to_omml(cls, latex_str: str) -> Optional[etree._Element]:
        """
        Converts a LaTeX formula string into an OMML XML Element (<m:oMath>).
        Uses Microsoft Office MML2OMML.XSL when available, with automatic pure-Python
        fallback via mathml2omml so any Windows machine works out-of-the-box.
        """
        cls._init_xslt()
        if not cls._xslt_found and not HAS_MATHML2OMML:
            return None

        latex_clean = latex_str.strip()
        if not latex_clean:
            return None

        # Pre-clean LaTeX syntax for latex2mathml
        latex_clean = re.sub(r'\x09ext\b', r'\\text', latex_clean)
        latex_clean = re.sub(r'\\ext\{([^}]+)\}', r'\\text{\1}', latex_clean)
        latex_clean = re.sub(rf'\\ext\s*({cls.UNIT_PATTERN})\b', r'\\text{ \1}', latex_clean)
        latex_clean = re.sub(r'\\ext\b', r'\\text', latex_clean)
        latex_clean = re.sub(r'(?<![a-zA-Z\\])ext\{([^}]+)\}', r'\\text{\1}', latex_clean)
        latex_clean = re.sub(rf'(?<![a-zA-Z\\])ext\s*({cls.UNIT_PATTERN})\b', r'\\text{ \1}', latex_clean)
        latex_clean = re.sub(rf'(\d+(?:\{{,}}\d+)?)\s*\\text\{{\s*({cls.UNIT_PATTERN})\s*\}}', r'\1\\text{ \2}', latex_clean)

        # Normalize double backslashes before LaTeX commands: \\dfrac -> \dfrac, \\in -> \in
        latex_clean = re.sub(r'\\{2,}([a-zA-Z]+)', r'\\\1', latex_clean)
        # Expand shorthand fractions: \frac12 -> \frac{1}{2}
        latex_clean = re.sub(r'\\d?frac([0-9a-zA-Z])([0-9a-zA-Z])(?![a-zA-Z])', r'\\frac{\1}{\2}', latex_clean)
        # replace \dfrac with \frac
        latex_clean = re.sub(r'\\dfrac(?=\{)', r'\\frac', latex_clean)
        # replace {,} with ,
        latex_clean = latex_clean.replace(r'{,}', ',')
        # replace \parallel with \Vert
        latex_clean = latex_clean.replace(r'\parallel', r'\Vert')
        # replace common spaces
        latex_clean = latex_clean.replace(r'\;', ' ').replace(r'\,', ' ').replace(r'\ ', ' ')

        try:
            mathml = latex2mathml.converter.convert(latex_clean)
            if cls._xslt_found and cls._transform is not None:
                mml_doc = etree.fromstring(mathml.encode('utf-8'))
                cls._enhance_mathml_accents(mml_doc)
                omml_tree = cls._transform(mml_doc)
                root = omml_tree.getroot()
                cls._enhance_omml_accents(root)
                return root
            return cls._convert_mathml_fallback(mathml)
        except Exception as e:
            logger.debug(f"Không thể chuyển đổi công thức sang OMML ({latex_str}): {e}")
            return None
