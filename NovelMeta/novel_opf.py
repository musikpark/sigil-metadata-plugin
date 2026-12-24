"""Read and patch the open EPUB 3 package through Sigil's BookContainer."""
from datetime import date, datetime, timezone
from uuid import uuid4
import re
import unicodedata
from lxml import etree as ET

OPF = "{http://www.idpf.org/2007/opf}"
DC = "{http://purl.org/dc/elements/1.1/}"
ET.register_namespace("dc", DC[1:-1])
KEY = "schema:keywords"
STATE = "schema:creativeWorkStatus"
END = "schema:endDate"
MOD = "dcterms:modified"
SIMPLE = ("title", "publisher", "language", "date", "description")
TYPES = ("genres", "tags")
ROLES = {
    "trl": "번역", "ill": "삽화", "edt": "편집", "aut": "공동 저자",
    "cov": "표지 디자인", "art": "그림", "clr": "채색",
    "pnc": "연필화", "ink": "잉크 작업", "ltr": "레터링",
}
# Komga 1.30.3 treats all unrecognized dc:creator codes as writers.
KOMGA = {"aut":"Writer","trl":"Translator","edt":"Editor","ill":"Penciller",
         "art":"Penciller","clr":"Colorist","cov":"Cover"}


def check_people(creator, people, original):
    def entries(author, credits):
        return ([("aut", author.casefold())] if author else []) + [
            (code, name.casefold()) for _,code,name in credits]
    before=entries(original["creator"],original["people"])
    after=entries(creator,people)
    for key in set(after):
        if after.count(key)>max(1,before.count(key)):
            raise ValueError("같은 이름과 역할이 중복되었습니다. 한 번만 입력하세요.")
    for token,code,name in people:
        if not name.strip() or code not in ROLES:
            raise ValueError("참여자의 이름과 역할을 확인하세요.")


def norm(s):
    return "".join(unicodedata.normalize("NFKC", s).casefold().split())


def unique(words):
    found = {}
    for w in words:
        if norm(w):
            found.setdefault(norm(w), w.strip())
    return list(found.values())


def split(text):
    return unique(re.split(r"[,，、\r\n\u2028\u2029]+", text))


def get_text(n):
    return "".join(n.itertext()).strip() if n is not None else ""


def source_lines(text):
    # Commas, case and internal whitespace can be significant in a source.
    return [s.strip() for s in text.splitlines() if s.strip()]


def validate(v, old):
    check_people(v["creator"],v["people"],old)
    if not v["title"]:
        raise ValueError("작품명을 입력하세요.")
    if not v["language"] or (v["language"] != old["language"] and not re.fullmatch(
            r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*|[xX](?:-[A-Za-z0-9]{1,8})+", v["language"])):
        raise ValueError("언어에는 ko, ja, en, zh-Hant 같은 언어 코드를 입력하세요.")
    d = v["date"]
    if d != old["date"] and d:
        try:
            if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", d):
                raise ValueError
            date.fromisoformat(d + {4:"-01-01", 7:"-01", 10:""}[len(d)])
        except ValueError:
            raise ValueError("출간일은 실제 날짜로 입력하세요. 예시  2023, 2023-10, 2023-10-24") from None
    end = v["end_date"]
    if end and end != old["end_date"]:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",end):
                raise ValueError
            date.fromisoformat(end)
        except ValueError:
            raise ValueError("완결일을 연-월-일 형식으로 입력하거나 비워 두세요. 예시  2025-03-14") from None
    if v["direction"] != old["direction"] and v["direction"] not in (None, "ltr", "rtl"):
        raise ValueError("지원하지 않는 페이지 방향입니다.")
    if v["state"] != old["state"] and v["state"] not in (None,"ended","ongoing","hiatus","abandoned"):
        raise ValueError("지원하지 않는 연재 상태입니다.")


class Book:
    def __init__(self, bk):
        if not str(bk.epub_version()).startswith("3"):
            raise ValueError("NovelMeta는 EPUB 3에서만 사용할 수 있습니다.")
        self.start = bk.getpackagetag()
        end = re.match(r"\s*<([^\s>]+)", self.start).group(1)
        xml = self.start + bk.getmetadataxml() + "</" + end + ">"
        root = ET.fromstring(xml.encode(), ET.XMLParser(resolve_entities=False, no_network=True))
        self.m = root.find(OPF + "metadata")
        if self.m is None:
            raise ValueError("EPUB의 metadata 요소를 찾을 수 없습니다.")
        self.ids = set(ET.fromstring(bk.get_opf().encode(), ET.XMLParser(
            resolve_entities=False, no_network=True)).xpath("//@id"))
        self.primary = root.get("unique-identifier")
        self.uid = next((n for n in self.m.findall(DC+"identifier")
                         if self.primary and n.get("id") == self.primary), None)
        self.identifier = get_text(self.uid)
        self.modified = get_text(next(iter(self.props(MOD)), None))
        self.single = {k:self.m.find(DC + k) for k in SIMPLE}
        # Prefer the main title, and an explicit author over editors and illustrators.
        for title in self.m.findall(DC+"title"):
            if "main" in self.refined(title,"title-type"):
                self.single["title"] = title
                break
        def roles(n):
            result = self.refined(n,"role")
            if n.get(OPF+"role"):
                result.append(n.get(OPF+"role"))
            return result
        creators = self.m.findall(DC+"creator")
        self.single["creator"] = next((n for n in creators if "aut" in roles(n)),
                                      next((n for n in creators if not roles(n)), None))
        self.person_nodes = {}
        self.protected = []
        people=[]
        for node in self.m:
            if node.tag not in (DC+"creator",DC+"contributor") or node is self.single["creator"]:
                continue
            refs=self.role_nodes(node)
            code=get_text(refs[0]) if refs else node.get(OPF+"role")
            if not code and node.tag==DC+"creator":
                code="aut"
            if (code not in ROLES or len(refs)>1 or len(node) or not get_text(node) or
                    (refs and (refs[0].get("scheme") not in (None,"marc:relators")
                               or len(refs[0]) or node.get(OPF+"role")))):
                self.protected.append(get_text(node))
                continue
            token=len(self.person_nodes)
            self.person_nodes[token]=node
            people.append((token,code,get_text(node)))
        self.old = {k:get_text(n) for k,n in self.single.items()}
        self.old.update(
            people=people,
            source="\n".join(get_text(n) for n in self.m.findall(DC+"source")),
            end_date=get_text(next(iter(self.props(END)),None)),
            genres=unique(get_text(n) for n in self.m.findall(DC+"subject")),
            tags=split("\n".join(get_text(n) for n in self.props(KEY))),
            state=get_text(next(iter(self.props(STATE)),None)) or None,
            direction=bk.getspine_ppd())

    def props(self, prop):
        return [n for n in self.m.findall(OPF+"meta") if n.get("property")==prop
                and n.get("refines") is None]

    def refined(self,n,key):
        if not n.get("id"):
            return []
        return [get_text(x) for x in self.m.findall(OPF+"meta")
                if x.get("refines") == "#"+n.get("id") and x.get("property")==key]

    def role_nodes(self,node):
        return [n for n in self.m.findall(OPF+"meta") if node.get("id")
                and n.get("refines")=="#"+node.get("id") and n.get("property")=="role"]

    def set_role(self,node,code):
        if not node.get("id"):
            node.set("id",self.unused("cre" if node.tag==DC+"creator" else "con"))
        refs = self.role_nodes(node)
        node.attrib.pop(OPF+"role",None)
        if refs:
            refs[0].text=code
            refs[0].set("scheme","marc:relators")
        else:
            self.add(OPF+"meta",code,refines="#"+node.get("id"),property="role",scheme="marc:relators")

    def set_people(self,people):
        old = {i:(code,name) for i,code,name in self.old["people"]}
        keep = {i for i,_,_ in people if i is not None}
        for i,n in self.person_nodes.items():
            if i not in keep:
                self.remove(n)
        main=self.single["creator"]
        if (main is not None and main.getparent() is self.m and not self.role_nodes(main)
                and not main.get(OPF+"role") and any(code=="aut" for _,code,_ in people)):
            self.set_role(main,"aut")
        for i,code,name in people:
            tag=DC+("creator" if code in KOMGA else "contributor")
            if i is None:
                n=self.add(tag,name)
                self.set_role(n,code)
            else:
                n=self.person_nodes[i]
                if name!=old[i][1]:
                    n.text=name
                if code!=old[i][0]:
                    n.tag=tag
                    self.set_role(n,code)

    def unused(self, base):
        value = base
        i = 1
        while value in self.ids:
            i += 1
            value = base+str(i)
        self.ids.add(value)
        return value

    def add(self, tag, value, **attrs):
        n = ET.SubElement(self.m,tag,**attrs)
        n.text = value
        n.tail = "\n"
        return n

    def remove(self,n):
        refs = [x for x in self.m if n.get("id") and x.get("refines")=="#"+n.get("id")]
        if any(x.get("property")!="role" or x.get("id") for x in refs):
            raise ValueError("이 항목을 참조하는 추가 정보가 있어 삭제할 수 없습니다. Sigil에서 확인하세요.")
        for x in refs:
            self.m.remove(x)
        self.m.remove(n)

    def set_one(self, key, value):
        n = self.single[key]
        if n is not None:
            if len(n):
                raise ValueError("내부에 다른 요소가 있는 항목은 Sigil에서 직접 편집하세요.")
            if value:
                n.text = value
            else:
                self.remove(n)
        elif value:
            if key == "creator":
                uid = self.unused("cre")
                self.add(DC+key,value,id=uid)
                self.add(OPF+"meta","aut",refines="#"+uid, property="role",scheme="marc:relators")
            else:
                self.add(DC+key,value)

    def set_sources(self, text):
        values = source_lines(text)
        nodes = self.m.findall(DC+"source")
        # Reserve every unchanged node before handling edits or deletions.
        # In particular, deleting the first line must not move its ID to line two.
        unused = list(nodes)
        result = []
        for value in values:
            match = next((n for n in unused if get_text(n)==value),None)
            result.append(match)
            if match is not None:
                unused.remove(match)
        if any(n.attrib or len(n) for n in unused) and result.count(None) not in (0,len(unused)):
            raise ValueError("추가 속성이 있는 출처를 바꿀 때는 수정과 삭제를 나누어 적용하세요.")
        for i,n in enumerate(result):
            if n is not None:
                continue
            n = unused.pop(0) if unused else ET.Element(DC+"source")
            if len(n):
                raise ValueError("하위 요소가 있는 출처는 Sigil에서 직접 편집하세요.")
            n.text = values[i]
            result[i] = n
        for n in unused:
            self.remove(n)
        slots = [self.m.index(n) for n in nodes if n not in unused]
        for n in nodes:
            if n not in unused:
                self.m.remove(n)
        for i,n in enumerate(result):
            self.m.insert(slots[i] if i<len(slots) else len(self.m),n)
            n.tail = n.tail or "\n"

    def words(self, kind, values):
        genre = kind == "genres"
        nodes = self.m.findall(DC+"subject") if genre else self.props(KEY)
        # Keep existing IDs, refinements and language attributes on matching values.
        kept = {}
        for n in nodes:
            text = get_text(n)
            if text in values and text not in kept:
                kept[text] = n
            else:
                if len(n) or set(n.attrib) - (set() if genre else {"property"}):
                    raise ValueError("추가 속성이 있는 장르나 태그의 삭제는 Sigil에서 직접 진행하세요.")
                self.remove(n)
        for text in values:
            if text not in kept:
                if genre:
                    self.add(DC+"subject",text)
                else:
                    self.add(OPF+"meta",text,property=KEY)

    def set_prop(self, key, value):
        nodes = self.props(key)
        if len(nodes)>1 or any(len(n) for n in nodes):
            raise ValueError(key+" 항목이 여러 개이거나 복잡합니다. Sigil에서 확인하세요.")
        if nodes:
            if value:
                nodes[0].text=value
            else:
                self.remove(nodes[0])
        elif value:
            self.add(OPF+"meta",value,property=key)

    def apply(self, bk, v):
        validate(v,self.old)
        if v==self.old and self.identifier and self.modified:
            return False
        # Stage changes on a detached tree. Even a late validation failure is safe to retry.
        b = Book(bk)
        for key in b.single:
            if v[key] != self.old[key]:
                b.set_one(key,v[key])
        if v["people"]!=self.old["people"]:
            b.set_people(v["people"])
        if v["source"] != self.old["source"]:
            b.set_sources(v["source"])
        if v["end_date"] != self.old["end_date"]:
            b.set_prop(END,v["end_date"] or None)
        for kind in TYPES:
            if v[kind]!=self.old[kind]:
                b.words(kind,v[kind])
        if v["state"]!=self.old["state"]:
            b.set_prop(STATE,v["state"])
        package = self.start
        if not self.identifier:
            if b.uid is not None:
                b.uid.text = "urn:uuid:"+str(uuid4())
            else:
                uid = self.primary or b.unused("bookid")
                if self.primary and uid in self.ids:
                    raise ValueError("대표 식별자 ID가 다른 요소에서 사용 중입니다.")
                b.add(DC+"identifier","urn:uuid:"+str(uuid4()),id=uid)
                if not self.primary:
                    package = re.sub(r'\sunique-identifier\s*=\s*("[^"]*"|\x27[^\x27]*\x27)',"",package)
                    package = package.rstrip()[:-1]+' unique-identifier="'+uid+'">\n'
        b.set_prop(MOD,datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        # Keep namespace declarations inherited from the package on the package.
        tree = ET.tostring(b.m.getparent(),encoding="unicode")
        fragment = tree[tree.index(">")+1:tree.rindex("</")].strip()+"\n"
        if package != self.start:
            bk.setpackagetag(package)
        bk.setmetadataxml(fragment)
        if v["direction"]!=self.old["direction"]:
            bk.setspine_ppd(v["direction"])
        return True
