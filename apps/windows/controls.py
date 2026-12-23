import ctypes
import math
from PySide6.QtCore import QTimer, QEvent
from PySide6.QtGui import QRadialGradient, QPixmap
from PySide6.QtCore import Qt, QVariantAnimation, QEasingCurve, QPointF, QSize, QRectF
from PySide6.QtGui import QColor, QPainter, QLinearGradient, QPen
from PySide6.QtWidgets import QComboBox, QListView, QSizePolicy
from PySide6.QtWidgets import (QWidget, QPushButton, QHBoxLayout, QAbstractButton,
                               QLabel, QFrame, QVBoxLayout, QToolTip)


class AmbientCanvas(QWidget):
    lights = (
        ((.15,.04),(.57,.36),14,"#ad91ff","#6347cc",.27,.28),
        ((.90,.87),(.46,.65),19,"#5e9cff","#4080f5",.23,.21),
        ((.93,.16),(.54,-.08),11,"#f563ad","#f563ad",.17,.16),
    )

    def __init__(self, owner):
        super().__init__(owner)
        self.phase = 0
        self.dark = False
        self.glows = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        owner.installEventFilter(self)

    def theme(self, dark):
        self.dark = dark
        self.glows.clear()
        for _,_,_,night,day,a,b in self.lights:
            pix = QPixmap(256,256)
            pix.fill(Qt.transparent)
            painter = QPainter(pix)
            gradient = QRadialGradient(128,128,128)
            color = QColor(night if dark else day)
            for at,alpha in ((0,1),(.5,.56),(1,0)):
                color.setAlphaF(alpha*(a if dark else b))
                gradient.setColorAt(at,color)
            painter.fillRect(pix.rect(),gradient)
            painter.end()
            self.glows.append(pix)
        self.motion()
        self.update()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Show,QEvent.Hide,QEvent.WindowStateChange,
                            QEvent.WindowActivate,QEvent.WindowDeactivate):
            QTimer.singleShot(0,self.motion)
        return False

    def motion(self):
        enabled = ctypes.c_int()
        ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(enabled),0)
        if enabled.value and self.isVisible() and self.window().isActiveWindow() and not self.window().isMinimized():
            self.timer.start(66)
        else:
            self.timer.stop()

    def advance(self):
        self.phase += .066
        self.update()

    def paintEvent(self,event):
        p = QPainter(self)
        p.fillRect(self.rect(),QColor("#0c101a" if self.dark else "#f6f6fb"))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w,h = self.width(),self.height()
        radius = min(800,round(max(w,h)*.54))
        for (start,end,period,*_),pix in zip(self.lights,self.glows):
            t = (1-math.cos(math.pi*self.phase/period))/2
            x,y = (a+(b-a)*t for a,b in zip(start,end))
            p.drawPixmap(round(w*x)-radius,round(h*y)-radius,2*radius,2*radius,pix)


def animate(widget, start, end, setter, ms=460):
    if hasattr(widget, "motion"):
        widget.motion.stop()
        widget.motion.deleteLater()
    enabled = ctypes.c_int()
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    if not enabled.value or not widget.window().isActiveWindow():
        setter(end)
        return
    curve = QEasingCurve(QEasingCurve.BezierSpline)
    curve.addCubicBezierSegment(QPointF(.22,.75), QPointF(.22,1), QPointF(1,1))
    a = widget.motion = QVariantAnimation(widget)
    a.setDuration(ms)
    a.setEasingCurve(curve)
    a.setStartValue(float(start))
    a.setEndValue(float(end))
    a.valueChanged.connect(setter)
    a.start()


def text(layout, message, role="", stretch=0):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(message)
    label.setObjectName(role)
    layout.addWidget(label, stretch)
    return label


def panel(layout, role="panel", horizontal=False):
    frame = QFrame()
    frame.setObjectName(role)
    layout.addWidget(frame)
    content = (QHBoxLayout if horizontal else QVBoxLayout)(frame)
    content.setContentsMargins(20,18,20,18)
    content.setSpacing(14)
    return content


class Picker(QComboBox):
    def __init__(self):
        super().__init__()
        self.setView(QListView())
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(36)
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)

    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.palette().windowText().color(),1.6,Qt.SolidLine,Qt.RoundCap))
        x,y = self.width()-17,self.height()/2
        sign = -1 if self.view().isVisible() else 1
        for dx in (-4,4):
            p.drawLine(QPointF(x+dx,y-1.5*sign),QPointF(x,y+1.5*sign))


class Switch(QAbstractButton):
    def __init__(self, title, value, changed):
        super().__init__()
        self.setAccessibleName(title)
        self.setText(title)
        self.setCheckable(True)
        self.setChecked(value)
        self.posn = float(value)
        self.setFixedHeight(30)
        self.setMinimumWidth(self.fontMetrics().horizontalAdvance(title)+70)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.toggled.connect(lambda v: animate(self,self.posn,int(v),self.move_thumb))
        self.toggled.connect(changed)
        self.setCursor(Qt.PointingHandCursor)

    def move_thumb(self, value):
        self.posn = value
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(self.palette().windowText().color())
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.text())
        p.setPen(Qt.NoPen)
        dark = self.palette().windowText().color().lightness()>128
        off,on = ("#515d75","#a48afc") if dark else ("#a8afc2","#684ad5")
        a,b = QColor(off),QColor(on)
        track = QColor(*(round(x+(y-x)*self.posn) for x,y in zip(a.getRgb(),b.getRgb())))
        p.setBrush(track.lighter(108) if self.underMouse() else track)
        x = self.width()-46
        p.drawRoundedRect(x,3,42,24,12,12)
        thumb = QRectF(x+3+18*self.posn,6,18,18)
        p.setBrush(QColor(18,19,45,55))
        p.drawEllipse(thumb.translated(0,1.2))
        p.setBrush(Qt.white)
        p.drawEllipse(thumb)
        if self.hasFocus() and self.testAttribute(Qt.WA_KeyboardFocusChange):
            p.setPen(b)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(x-2,1,46,28,14,14)


class Segments(QWidget):
    def __init__(self, titles, value, changed):
        super().__init__()
        self.index = value
        self.slide = float(value)
        self.buttons = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        for i, name in enumerate(titles):
            b = QPushButton(name)
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setChecked(i==value)
            b.clicked.connect(lambda _, n=i: self.select(n,changed))
            layout.addWidget(b,1)
            self.buttons.append(b)
        self.setMinimumWidth(len(titles)*(max(self.fontMetrics().horizontalAdvance(s) for s in titles)+26))

    def select(self, i, changed):
        self.index = i
        for j, b in enumerate(self.buttons):
            b.setChecked(i==j)
        animate(self,self.slide,i,self.advance)
        changed(i)

    def advance(self, value):
        self.slide = value
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(128,132,180,35))
        p.drawRoundedRect(self.rect(),10,10)
        p.setBrush(QColor("#51427e" if self.palette().windowText().color().lightness()>128 else "#ffffff"))
        w = self.width()/len(self.buttons)
        p.drawRoundedRect(round(w*self.slide)+2,2,int(w)-4,self.height()-4,8,8)


class Hours(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(310,134)
        self.setMouseTracking(True)
        self.values = [0]*24
        self.hover = -1

    def show_values(self, values, reveal):
        if values==self.values and not reveal and hasattr(self,"bars"):
            return
        old = [0]*24 if reveal else getattr(self,"bars",self.values)
        self.values = values
        def draw(t):
            self.bars = [a+(b-a)*t for a,b in zip(old,values)]
            self.update()
        self.bars = old
        animate(self,0,1,draw,360 if reveal else 220)

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()-25
        step = self.width()/24
        peak = max(60,max(self.values))
        gradient = QLinearGradient(0,0,0,h)
        gradient.setColorAt(0,QColor("#b6a1ff"))
        gradient.setColorAt(1,QColor("#7554dc"))
        p.setPen(Qt.NoPen)
        p.setPen(QColor(135,138,176,55))
        for grid in range(5):
            y = round(h*grid/4)
            p.drawLine(0,y,self.width(),y)
        p.setPen(Qt.NoPen)
        for i,v in enumerate(self.bars):
            x,w = round(step*i)+2,max(4,int(step)-5)
            p.setBrush(QColor(127,122,185,38))
            p.drawRoundedRect(x,h-3,w,3,1,1)
            if v:
                height = max(4,round(v*h/peak))
                p.setBrush(QColor("#46c5a3") if i==self.hover or i==self.values.index(max(self.values)) else gradient)
                p.drawRoundedRect(x,h-height,w,height,5,5)
        p.setPen(self.palette().windowText().color())
        for i in range(0,25,6):
            p.drawText(round((self.width()-36)*i/24),self.height()-3,f"{i:02}:00")

    def mouseMoveEvent(self,event):
        self.hover = min(23,max(0,int(event.position().x()*24/self.width())))
        seconds = int(self.values[self.hover])
        pos = event.globalPosition().toPoint()
        pos.setX(min(pos.x(),self.window().frameGeometry().right()-205))
        QToolTip.showText(pos,f"{self.hover:02}:00 – {self.hover+1:02}:00   ·   {seconds//3600}h {seconds//60%60}m {seconds%60}s",self)
        self.update()

    def leaveEvent(self,event):
        self.hover = -1
        self.update()
