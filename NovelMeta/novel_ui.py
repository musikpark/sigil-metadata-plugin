"""Reusable Korean editor widgets. No network access or direct EPUB file I/O."""
from difflib import SequenceMatcher
from PySide6 import QtWidgets as W, QtGui as G
from PySide6.QtCore import Qt, QSize, Signal
from novel_opf import norm, split, unique, TYPES, ROLES, KOMGA, DC, check_people

STATES = [(None,"미지정"), ("ongoing","연재 중"), ("ended","완결"),
          ("hiatus","휴재"), ("abandoned","연재 중단")]
DIRECTIONS = [(None,"미지정"), ("ltr","왼쪽 → 오른쪽"), ("rtl","오른쪽 → 왼쪽")]
LANGS = [("ko","한국어"), ("ja","일본어"), ("en","영어"), ("zh","중국어"),
         ("zh-Hans","중국어 간체"),("zh-Hant","중국어 번체")]
LABELS = dict(title="작품명", creator="저자", publisher="출판사", language="언어",
              date="출간일", source="원작 링크", description="작품 소개")


def label(text, role=""):
    w = W.QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setObjectName(role)
    return w


def button(text, handler, role=""):
    w = W.QPushButton(text)
    w.setAutoDefault(False)
    w.setDefault(False)
    w.clicked.connect(handler)
    w.setObjectName(role)
    return w


def choice(items, current):
    w = W.QComboBox()
    for value, text in items:
        w.addItem(text,value)
    keys = [k for k,t in items]
    if current not in keys:
        w.addItem(str(current),current)
        keys.append(current)
    w.setCurrentIndex(keys.index(current))
    return w


def style(dark):
    bg,fg,muted,base,border,accent,hover,soft,chip = (
        ("#1a2029","#edf2f8","#b3c0d2","#242d39","#425063","#325dc1","#416ece","#263e61","#b7d1ff")
        if dark else ("#f6f8fc","#192a43","#526680","#ffffff","#cdd6e4","#2656b5","#1a459c","#e2ebff","#204e9f"))
    return f"""
    QDialog, QWidget#body, QScrollArea {{background:{bg}; color:{fg};}}
    QWidget {{color:{fg}; font-family:"Malgun Gothic"; font-size:10pt;}}
    QLabel {{background:transparent;}}
    QLabel#section {{font-weight:700; font-size:12pt;}}
    QLabel#field {{font-weight:600;}}
    QLabel#muted, QLabel#small {{color:{muted}; font-size:9pt;}}
    QLabel#small {{font-size:8.5pt;}}
    QLineEdit, QComboBox, QPlainTextEdit {{background:{base}; border:1px solid {border};
        border-radius:5px; padding:5px 8px; min-height:20px; selection-background-color:{accent}; selection-color:white;}}
    QComboBox QAbstractItemView {{background:{base}; color:{fg}; selection-background-color:{accent}; selection-color:white;}}
    QComboBox QLineEdit {{padding:0; border:none; min-height:18px;}}
    QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{border-color:{accent};}}
    QPushButton {{background:{base};border:1px solid {border};border-radius:5px;
        padding:5px 13px; min-height:20px; font-weight:600;}}
    QPushButton:hover, QPushButton:focus {{background:{soft};color:{chip};border-color:{chip};}}
    QPushButton#apply {{background:{accent};color:white;border-color:{accent};padding:5px 24px;}}
    QPushButton#apply:hover, QPushButton#apply:focus {{background:{hover};border-color:{hover};}}
    QPushButton#info {{color:{chip};border:none; background:transparent; padding:4px 0;}}
    QPushButton#info:hover {{text-decoration:underline;}}
    QFrame#rule {{background:{border}; border:0;}}
    QListWidget {{background:{bg}; border:0; outline:none;}}
    QMenu {{background:{base};color:{fg};border:1px solid {border};padding:4px;}}
    QMenu::item:selected {{background:{soft};color:{chip};}}
    """


class ChipPainter(W.QStyledItemDelegate):
    def paint(self,painter,option,index):
        painter.save()
        painter.setRenderHint(G.QPainter.Antialiasing)
        dark=option.palette.base().color().lightness()<128
        accent,soft,base,border,fg=(("#b7d1ff","#263e61","#242d39","#425063","#edf2f8") if dark
                                     else ("#204e9f","#e2ebff","#ffffff","#cdd6e4","#192a43"))
        over=option.state & (W.QStyle.State_MouseOver|W.QStyle.State_HasFocus)
        active=self.parent().picked or over
        painter.setBrush(G.QColor(soft if active else base))
        painter.setPen(G.QColor(accent if over else soft if active else border))
        painter.drawRoundedRect(option.rect.adjusted(0,0,-1,-1),6,6)
        painter.setPen(G.QColor(accent if active else fg))
        rect=option.rect.adjusted(5,0,-5,0)
        text=option.fontMetrics.elidedText(index.data(),Qt.ElideMiddle,rect.width())
        painter.drawText(rect,Qt.AlignCenter,text)
        painter.restore()


class Chips(W.QListWidget):
    triggered = Signal(str)
    forget = Signal(str)

    def __init__(self, picked):
        super().__init__()
        self.picked = picked
        self.setMouseTracking(True)
        self.setItemDelegate(ChipPainter(self))
        if picked:
            self.setObjectName("picked")
        self.setFlow(W.QListView.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(W.QListView.Adjust)
        self.setMovement(W.QListView.Static)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.setSpacing(2)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Fixed)
        self.itemClicked.connect(lambda item:self.triggered.emit(item.data(Qt.UserRole)))
        if not picked:
            self.setContextMenuPolicy(Qt.CustomContextMenu)
            self.customContextMenuRequested.connect(self.menu)

    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Return,Qt.Key_Enter,Qt.Key_Space,Qt.Key_Delete) and self.currentItem():
            text = self.currentItem().data(Qt.UserRole)
            if e.key()==Qt.Key_Delete and not self.picked:
                self.forget.emit(text)
            else:
                self.triggered.emit(text)
        else:
            super().keyPressEvent(e)

    def menu(self,pos):
        item=self.itemAt(pos)
        if item:
            text = item.data(Qt.UserRole)
            menu=W.QMenu(self)
            action=menu.addAction("이전 목록에서 삭제")
            if menu.exec(self.viewport().mapToGlobal(pos)) == action:
                self.forget.emit(text)
            menu.deleteLater()

    def populate(self, values):
        self.clear()
        for name in values:
            item=W.QListWidgetItem((name+"  ×") if self.picked else ("+  "+name))
            item.setSizeHint(QSize(min(290,self.fontMetrics().horizontalAdvance(item.text())+24),28))
            item.setData(Qt.UserRole,name)
            item.setToolTip(name+("  ·  선택 해제" if self.picked else "  ·  추가 / 우클릭으로 목록에서 삭제"))
            self.addItem(item)
        self.scrollToTop()


class Vocabulary(W.QWidget):
    def __init__(self, name, current, previous):
        super().__init__()
        self.name = name
        self.values = list(current)
        self.history = unique(current+previous)
        outer=W.QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(4)
        header=W.QHBoxLayout()
        self.heading=label(name,"field")
        header.addWidget(self.heading)
        header.addStretch()
        self.hint=label("","small")
        header.addWidget(self.hint)
        outer.addLayout(header)
        self.selected=Chips(True)
        self.selected.setAccessibleName("선택한 "+name)
        self.selected.triggered.connect(self.remove)
        self.selected.setFixedHeight(66)
        outer.addWidget(self.selected)
        self.input=W.QLineEdit()
        self.input.setPlaceholderText(name+" 검색 또는 입력  ·  쉼표로 구분")
        self.input.setClearButtonEnabled(True)
        self.input.returnPressed.connect(self.commit)
        self.input.textChanged.connect(self.refresh)
        row=W.QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.input)
        row.addWidget(button("추가", self.commit))
        outer.addLayout(row)
        self.caption=label("","small")
        outer.addWidget(self.caption)
        self.suggestions=Chips(False)
        self.suggestions.setAccessibleName("이전에 사용한 "+name)
        self.suggestions.setFixedHeight(66)
        self.suggestions.triggered.connect(self.choose)
        self.suggestions.forget.connect(self.forget)
        outer.addWidget(self.suggestions)
        self.redraw()

    def redraw(self):
        self.selected.populate(self.values)
        self.heading.setText(self.name+"  "+str(len(self.values)))
        self.refresh()

    def refresh(self,*_):
        s=norm(self.input.text().replace("，",",").replace("、",",").split(",")[-1])
        picked={norm(t) for t in self.values}
        options=[t for t in self.history if norm(t) not in picked]
        ranked=[]
        if s:
            for t in options:
                k=norm(t)
                if k.startswith(s):
                    rank=0
                elif s in k:
                    rank=1
                elif len(s)>=2 and SequenceMatcher(None,s,k).ratio()>=0.60:
                    rank=2
                else:
                    continue
                ranked.append((rank,t))
            options=[t for r,t in sorted(ranked,key=lambda p:p[0])]
        self.hint.setText("이미 선택한 항목" if s and s in picked else "눌러서 해제" if self.values else "선택한 항목 없음")
        self.suggestions.populate(options)
        if s:
            self.caption.setText("비슷한 항목" if options else "일치하는 이전 항목 없음")
        else:
            self.caption.setText("이전에 사용한 "+self.name if options else "적용한 "+self.name+"는 다른 책에서 다시 고를 수 있습니다.")

    def choose(self, text):
        # A click completes only the last word of a comma-separated edit.
        parts=self.input.text().replace("，",",").replace("、",",").split(",")
        self.input.setText(", ".join(parts[:-1]+[text]))
        self.commit()

    def commit(self):
        words=split(self.input.text())
        canonical={norm(t):t for t in self.history}
        original=len(self.values)
        self.values=unique(self.values+[canonical.get(norm(t),t) for t in words])
        self.input.clear()
        self.redraw()
        self.input.setFocus()
        if words and len(self.values)==original:
            self.hint.setText("이미 선택한 항목")
        if len(self.values)>original:
            self.selected.scrollToBottom()

    def remove(self,text):
        self.values.remove(text)
        self.redraw()

    def forget(self,text):
        self.history.remove(text)
        self.refresh()

    def saved(self):
        return unique(self.values+self.history)


class PeopleDialog(W.QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.setWindowTitle("NovelMeta   ·   참여자")
        self.setStyleSheet(editor.styleSheet())
        self.setSizeGripEnabled(True)
        self.editor=editor
        self.rows=[]
        self.result_rows=[]
        self.options=[(code,f"{title}  ·  {code}") for code,title in ROLES.items()]
        layout=W.QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,16)
        layout.setSpacing(10)
        layout.addWidget(label("참여자","section"))
        helptext=label("대표 저자는 기본 정보에서 편집합니다. 한 사람이 여러 역할을 맡으면 역할별로 추가하세요.","muted")
        helptext.setWordWrap(True)
        layout.addWidget(helptext)
        scroller=W.QScrollArea()
        scroller.setFrameShape(W.QFrame.NoFrame)
        scroller.setWidgetResizable(True)
        self.panel=W.QWidget()
        self.panel.setObjectName("body")
        self.stack=W.QVBoxLayout(self.panel)
        self.stack.setContentsMargins(0,0,6,0)
        self.stack.setAlignment(Qt.AlignTop)
        self.stack.setSpacing(11)
        scroller.setWidget(self.panel)
        layout.addWidget(scroller,1)
        if editor.data.protected:
            tip=label(f"복합 역할 또는 기타 참여자 {len(editor.data.protected)}명은 원본 그대로 유지합니다.","small")
            tip.setToolTip(", ".join(editor.data.protected))
            layout.addWidget(tip)
        row=W.QHBoxLayout()
        row.addWidget(button("+ 참여자 추가",self.new_row))
        row.addStretch()
        row.addWidget(button("취소",self.reject))
        row.addWidget(button("확인",self.accept,"apply"))
        layout.addLayout(row)
        self.resize(552,min(438,self.screen().availableGeometry().height()-80))
        for item in editor.people:
            self.add_row(*item)
        if not self.rows:
            self.new_row()

    def new_row(self):
        self.add_row(None,"trl","")
        self.rows[-1][2].setFocus()

    def add_row(self,token,code,text):
        widget=W.QWidget()
        grid=W.QGridLayout(widget)
        grid.setContentsMargins(1,1,1,1)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        role=choice(self.options,code)
        role.setAccessibleName("역할")
        role.setMinimumWidth(143)
        name=W.QLineEdit(text)
        name.setAccessibleName("참여자 이름")
        name.setPlaceholderText("이름 또는 필명")
        hint=label("","small")
        hint.setWordWrap(True)
        def explain():
            selected=role.currentData()
            prev=self.editor.data.person_nodes.get(token)
            original=next((c for i,c,_ in self.editor.data.old["people"] if i==token),None)
            if prev is not None and original==selected and prev.tag==DC+"contributor":
                msg="기존 기여자 항목 유지  ·  Komga에 표시되지 않음"
            elif selected not in KOMGA:
                msg="EPUB에만 저장  ·  Komga에서 이 역할을 가져오지 않음"
                if prev is not None and original==selected and prev.tag==DC+"creator":
                    msg="기존 창작자 항목 유지  ·  Komga에서 저자로 표시될 수 있음"
            elif prev is not None and original==selected and self.editor.data.role_nodes(prev) and not self.editor.data.role_nodes(prev)[0].get("scheme"):
                msg="기존 역할 표기 유지  ·  Komga에서 저자로 표시될 수 있음"
            else:
                msg="Komga  ·  "+KOMGA[selected]
            hint.setText(msg)
        role.currentIndexChanged.connect(explain)
        explain()
        def drop():
            self.rows[:]=[row for row in self.rows if row[3] is not widget]
            self.stack.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        remove=button("삭제",drop)
        grid.addWidget(role,0,0)
        grid.addWidget(name,0,1)
        grid.addWidget(remove,0,2)
        grid.addWidget(hint,1,0,1,3)
        grid.setColumnStretch(1,1)
        self.stack.addWidget(widget)
        self.rows.append((token,role,name,widget))

    def accept(self):
        rows=[]
        for token,role,name,_ in self.rows:
            text=name.text().strip()
            if not text and token is None:
                continue
            if not text:
                W.QMessageBox.warning(self,"참여자","이름을 채우거나 삭제 버튼을 누르세요.")
                name.setFocus()
                return
            rows.append((token,role.currentData(),text))
        try:
            check_people(self.editor.fields["creator"].text().strip(),rows,self.editor.data.old)
        except ValueError as error:
            W.QMessageBox.warning(self,"참여자",str(error))
            return
        self.result_rows=rows
        super().accept()


class Editor(W.QDialog):
    def __init__(self, data, prefs, dark=False):
        super().__init__()
        self.data=data
        self.setWindowTitle("NovelMeta   ·   작품 정보")
        self.setStyleSheet(style(dark))
        self.setSizeGripEnabled(True)
        outer=W.QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        scroll=W.QScrollArea()
        scroll.setFrameShape(W.QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        body=W.QWidget()
        body.setObjectName("body")
        scroll.setWidget(body)
        outer.addWidget(scroll,1)
        columns=W.QHBoxLayout(body)
        columns.setContentsMargins(24,18,24,18)
        columns.setSpacing(21)
        left=W.QVBoxLayout()
        left.setSpacing(8)
        columns.addLayout(left,11)
        old=data.old
        self.people=list(old["people"])
        head=W.QHBoxLayout()
        head.addWidget(label("기본 정보","section"))
        head.addStretch()
        self.people_button=button("",self.edit_people,"info")
        self.people_button.setToolTip("공동 저자, 번역, 삽화, 편집 등 참여자 관리")
        self.update_count()
        head.addWidget(self.people_button)
        left.addLayout(head)
        self.fields={}
        for key in ("title","creator","publisher","date","end_date"):
            w=W.QLineEdit(old[key])
            w.setCursorPosition(0)
            w.setAccessibleName(LABELS.get(key,"완결일"))
            self.fields[key]=w
        self.fields["title"].setPlaceholderText("작품명 입력")
        self.fields["creator"].setToolTip("대표 저자 한 명을 편집합니다. 다른 저자와 기여자는 유지됩니다.")
        source = W.QPlainTextEdit()
        source.setAccessibleName("원작 링크 및 출처")
        source.setPlainText(old["source"])
        source.setLineWrapMode(W.QPlainTextEdit.NoWrap)
        source.setFixedHeight(84)
        source.setTabChangesFocus(True)
        source.setPlaceholderText("https://")
        source.setToolTip("한 줄마다 dc:source 한 개로 저장합니다. 빈 줄은 건너뜁니다.")
        self.fields["source"]=source
        self.fields["end_date"].setPlaceholderText("YYYY-MM-DD")
        self.fields["end_date"].setToolTip("연재가 끝난 날짜입니다. 비워 두면 저장하지 않습니다.")
        self.fields["date"].setPlaceholderText("YYYY-MM-DD")
        lang=choice([(k,t+"  ·  "+k) for k,t in LANGS],old["language"] or "ko")
        lang.setEditable(True)
        lang.setInsertPolicy(W.QComboBox.NoInsert)
        lang.setToolTip("목록에서 선택하거나 언어 코드를 입력하세요.")
        self.fields["language"]=lang
        grid=W.QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        for row,col,span,k in [(0,0,2,"title"),(2,0,1,"creator"),(2,1,1,"publisher"),
                               (4,0,1,"language"),(4,1,1,"date")]:
            grid.addWidget(label(LABELS[k],"field"),row,col,1,span)
            grid.addWidget(self.fields[k],row+1,col,1,span)
        grid.setColumnStretch(0,1)
        grid.setColumnStretch(1,1)
        left.addLayout(grid)
        source_label=W.QHBoxLayout()
        source_label.addWidget(label("원작 링크 및 출처","field"))
        source_label.addStretch()
        source_label.addWidget(label("한 줄에 하나씩","small"))
        left.addLayout(source_label)
        left.addWidget(source)
        left.addWidget(label("작품 소개","field"))
        desc=W.QPlainTextEdit()
        desc.setPlainText(old["description"])
        desc.setPlaceholderText("줄바꿈을 포함한 소개를 입력하세요.")
        desc.setTabChangesFocus(True)
        desc.setMinimumHeight(116)
        self.fields["description"]=desc
        left.addWidget(desc,1)
        rule=W.QFrame()
        rule.setFixedWidth(1)
        rule.setObjectName("rule")
        columns.addWidget(rule)
        right=W.QVBoxLayout()
        right.setSpacing(8)
        columns.addLayout(right,10)
        right.addWidget(label("분류와 읽기","section"))
        choices=W.QGridLayout()
        choices.setVerticalSpacing(6)
        choices.setHorizontalSpacing(10)
        self.state=choice(STATES,old["state"])
        self.direction=choice(DIRECTIONS,old["direction"])
        for col,(text,box) in enumerate([("연재 상태",self.state),("완결일 (선택)",self.fields["end_date"]),("페이지 넘김",self.direction)]):
            choices.addWidget(label(text,"field"),0,col)
            choices.addWidget(box,1,col)
            choices.setColumnStretch(col,(8,10,12)[col])
        right.addLayout(choices)
        self.words={}
        for key,title in zip(TYPES,("장르","태그")):
            previous=prefs.get(key,[])
            if not isinstance(previous,list):
                previous=[]
            widget=Vocabulary(title,old[key],[v for v in previous if isinstance(v,str)])
            self.words[key]=widget
            right.addSpacing(3)
            right.addWidget(widget)
        right.addStretch(1)
        right.addWidget(label("이전 목록에서 지우려면 해당 항목을 우클릭하세요.","small"))
        line=W.QFrame()
        line.setFixedHeight(1)
        line.setObjectName("rule")
        outer.addWidget(line)
        foot=W.QHBoxLayout()
        foot.setContentsMargins(24,12,24,13)
        foot.setSpacing(10)
        foot.addWidget(button("식별자 및 수정일",self.show_info,"info"))
        foot.addStretch()
        foot.addWidget(label("적용 후 Ctrl+S로 저장","muted"))
        foot.addWidget(button("취소",self.reject))
        foot.addWidget(button("적용",self.accept,"apply"))
        outer.addLayout(foot)
        self.ensurePolished()
        body.setMinimumWidth(720)
        screen=self.screen().availableGeometry()
        self.resize(min(892,screen.width()-48),min(max(670,body.minimumSizeHint().height()+64),screen.height()-80))
        self.fields["title"].setFocus()

    def update_count(self):
        count=len(self.people)+len(self.data.protected)
        self.people_button.setText("참여자 관리  ·  "+str(count) if count else "+ 참여자 추가")

    def edit_people(self):
        dialog=PeopleDialog(self)
        if dialog.exec()==W.QDialog.Accepted:
            self.people=dialog.result_rows
            self.update_count()
        dialog.deleteLater()

    def show_info(self):
        box=W.QMessageBox(self)
        box.setWindowTitle("EPUB 정보")
        box.setTextFormat(Qt.PlainText)
        box.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        box.setText("대표 식별자\n"+(self.data.identifier or "적용하면 UUID가 생성됩니다.")+
                    "\n\n마지막 수정일 (UTC)\n"+(self.data.modified or "미지정")+
                    "\n\n기존 식별자는 유지되며 수정일은 자동으로 관리됩니다.")
        box.exec()

    def values(self):
        v={k:w.text().strip() for k,w in self.fields.items() if isinstance(w,W.QLineEdit)}
        lang=self.fields["language"]
        idx=lang.findText(lang.currentText())
        v["language"]=lang.itemData(idx) if idx>=0 else lang.currentText().strip()
        source=self.fields["source"]
        v["source"]=source.toPlainText() if source.document().isModified() else self.data.old["source"]
        desc=self.fields["description"]
        v["description"]=desc.toPlainText().strip() if desc.document().isModified() else self.data.old["description"]
        v["state"]=self.state.currentData()
        v["direction"]=self.direction.currentData()
        v["people"]=list(self.people)
        for k,w in self.words.items():
            if w.input.text().strip():
                w.commit()
            v[k]=list(w.values)
        return v
