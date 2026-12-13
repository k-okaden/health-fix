#!/usr/bin/env python3
"""health-fix の iPhone ショートカット（未署名）を生成する。

使い方（Mac）:
    python3 ios-shortcuts/build.py      # ios-shortcuts/out/*.unsigned.shortcut を生成
    sh ios-shortcuts/sign.sh            # Mac の shortcuts コマンドで署名

設定値は下の SETTINGS を書き換えるか、インポート後にショートカット先頭の数値を編集する。
"""
import os
import plistlib
import uuid

SETTINGS = {
    "MIN": 48000,       # 最小歩数
    "MAX": 52000,       # 最大歩数
    "START_H": 0,       # 開始時（0〜23）
    "END_H": 8,         # 終了時（1〜24）
    "INTERVAL": 15,     # 区間の長さ（分）: 15 / 30 / 60
}
MAIN_NAME = "health-fix"
RANGE_NAME = "health-fix 期間"
HISTORY_PATH = "health-fix/history.csv"   # iCloud Drive/Shortcuts/ からの相対パス
STEPS_PER_MIN_CAP = 180

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

# 条件の種類（Shortcuts 内部値）
LT, LE, GT, GE, EQ, CONTAINS, HAS_VALUE = 0, 1, 2, 3, 4, 99, 100


# ---------- 値の参照 ----------
def var(name):
    return {"Type": "Variable", "VariableName": name}


def out(action):
    p = action["WFWorkflowActionParameters"]
    return {"Type": "ActionOutput", "OutputUUID": p["UUID"], "OutputName": p.get("_out", "Output")}


def attach(ref):
    return {"Value": ref, "WFSerializationType": "WFTextTokenAttachment"}


def text(*parts):
    """文字列と参照を連結したトークン文字列を作る。"""
    s, ranges = "", {}
    for part in parts:
        if isinstance(part, str):
            s += part
        else:
            pos = len(s.encode("utf-16-le")) // 2
            ranges["{%d, 1}" % pos] = part
            s += "￼"
    return {"Value": {"string": s, "attachmentsByRange": ranges}, "WFSerializationType": "WFTextTokenString"}


def num_or_ref(v):
    return v if isinstance(v, (int, float)) else attach(v)


def quantity(magnitude, unit):
    return {"Value": {"Magnitude": num_or_ref(magnitude), "Unit": unit}, "WFSerializationType": "WFQuantityFieldValue"}


# ---------- アクション ----------
class Builder:
    def __init__(self):
        self.actions = []

    def add(self, ident, out_name="Output", **params):
        params = {k: v for k, v in params.items() if v is not None}
        params["UUID"] = str(uuid.uuid4()).upper()
        a = {"WFWorkflowActionIdentifier": "is.workflow.actions." + ident, "WFWorkflowActionParameters": params}
        self.actions.append(a)
        a["WFWorkflowActionParameters"]["_out"] = out_name
        return a

    def setvar(self, name, ref):
        self.add("setvariable", WFVariableName=name, WFInput=attach(ref))

    def number(self, value, name=None):
        a = self.add("number", "Number", WFNumberActionNumber=value)
        if name:
            self.setvar(name, out(a))
        return a

    def random(self, lo, hi):
        return self.add("number.random", "Random Number",
                        WFRandomNumberMinimum=num_or_ref(lo), WFRandomNumberMaximum=num_or_ref(hi))

    def math(self, ref, op, operand, name=None):
        a = self.add("math", "Calculation Result", WFInput=attach(ref), WFMathOperation=op,
                     WFMathOperand=num_or_ref(operand))
        if name:
            self.setvar(name, out(a))
        return a

    def adjust_date(self, date_ref, op, amount=None, unit=None):
        return self.add("adjustdate", "Adjusted Date", WFDate=attach(date_ref), WFAdjustOperation=op,
                        WFDuration=quantity(amount, unit) if amount is not None else None)

    def notify(self, *parts):
        self.add("notification", WFNotificationActionTitle="health-fix", WFNotificationActionBody=text(*parts))

    # 制御構文
    def if_(self, ref, cond, number=None, string=None):
        gid = str(uuid.uuid4()).upper()
        self.add("conditional", GroupingIdentifier=gid, WFControlFlowMode=0, WFCondition=cond,
                 WFInput={"Type": "Variable", "Variable": attach(ref)},
                 WFNumberValue=number, WFConditionalActionString=string)
        return gid

    def else_(self, gid):
        self.add("conditional", GroupingIdentifier=gid, WFControlFlowMode=1)

    def endif(self, gid):
        self.add("conditional", GroupingIdentifier=gid, WFControlFlowMode=2)

    def repeat(self, count_ref):
        gid = str(uuid.uuid4()).upper()
        self.add("repeat.count", GroupingIdentifier=gid, WFControlFlowMode=0, WFRepeatCount=num_or_ref(count_ref))
        return ("repeat.count", gid)

    def repeat_each(self, ref):
        gid = str(uuid.uuid4()).upper()
        self.add("repeat.each", GroupingIdentifier=gid, WFControlFlowMode=0, WFInput=attach(ref))
        return ("repeat.each", gid)

    def end_repeat(self, handle):
        ident, gid = handle
        self.add(ident, GroupingIdentifier=gid, WFControlFlowMode=2)

    def build(self, accepts_input=False):
        for a in self.actions:
            a["WFWorkflowActionParameters"].pop("_out", None)
        return {
            "WFWorkflowClientVersion": "2302.0.4",
            "WFWorkflowMinimumClientVersion": 900,
            "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4282601983, "WFWorkflowIconGlyphNumber": 59765},
            "WFWorkflowImportQuestions": [],
            "WFWorkflowTypes": [],
            "WFQuickActionSurfaces": [],
            "WFWorkflowHasShortcutInputVariables": accepts_input,
            "WFWorkflowInputContentItemClasses": ["WFStringContentItem", "WFDateContentItem"] if accepts_input else [],
            "WFWorkflowOutputContentItemClasses": [],
            "WFWorkflowHasOutputFallback": False,
            "WFWorkflowActions": self.actions,
        }


# ---------- health-fix（本体）----------
def build_main():
    b = Builder()
    b.add("comment", WFCommentActionText="health-fix: 入力なし→今日、入力（yyyy-MM-dd）→その日の歩数を生成してヘルスケアに書き込む。下の数値が設定値。")
    for key, value in SETTINGS.items():
        b.number(value, key)

    # 対象日
    g = b.if_({"Type": "ExtensionInput"}, HAS_VALUE)
    d = b.add("detect.date", "Dates", WFInput=attach({"Type": "ExtensionInput"}))
    b.setvar("Day", out(d))
    b.else_(g)
    b.setvar("Day", {"Type": "CurrentDate"})
    b.endif(g)
    f = b.add("format.date", "Formatted Date", WFDateFormatStyle="Custom", WFDateFormat="yyyy-MM-dd",
              WFTimeFormatStyle="None", WFDate=attach(var("Day")))
    b.setvar("DayText", out(f))

    # 重複チェック
    hist = b.add("documentpicker.open", "File", WFGetFilePath=HISTORY_PATH, WFFileErrorIfNotFound=False,
                 WFShowFilePicker=False)
    htext = b.add("gettext", "Text", WFTextActionText=text(out(hist)))
    g = b.if_(out(htext), CONTAINS, string=text(var("DayText")))
    b.notify(var("DayText"), " は書き込み済みのためスキップしました")
    b.add("exit")
    b.endif(g)

    # 開始時刻
    sod = b.adjust_date(var("Day"), "Get Start of Day")
    base = b.adjust_date(out(sod), "Add", var("START_H"), "hr")
    b.setvar("Base", out(base))

    # 合計・区間数・上限
    t = b.random(var("MIN"), var("MAX"))
    b.setvar("T", out(t))
    a = b.math(var("END_H"), "-", var("START_H"))
    a = b.math(out(a), "×", 60)
    b.math(out(a), "÷", var("INTERVAL"), "N")
    b.math(var("INTERVAL"), "×", STEPS_PER_MIN_CAP, "C")

    # 重み（約20%は0、それ以外は60〜100）
    r = b.repeat(var("N"))
    p = b.random(1, 10)
    g = b.if_(out(p), LE, number=2)
    z = b.number(0)
    b.add("appendvariable", WFVariableName="Weights", WFInput=attach(out(z)))
    b.else_(g)
    w = b.random(60, 100)
    b.add("appendvariable", WFVariableName="Weights", WFInput=attach(out(w)))
    b.endif(g)
    b.end_repeat(r)
    s = b.add("statistics", "Sum", WFStatisticsOperation="Sum", WFInput=attach(var("Weights")))
    b.setvar("W", out(s))
    b.number(0, "Done")
    b.number(0, "R")

    # 配分と書き込み
    r = b.repeat_each(var("Weights"))
    last = b.math(var("Repeat Index"), "-", var("N"))
    g = b.if_(out(last), EQ, number=0)
    b.math(var("T"), "-", var("Done"), "S")
    b.else_(g)
    a = b.math(var("T"), "×", var("Repeat Item"))
    a = b.math(out(a), "÷", var("W"))
    a = b.add("round", "Rounded Number", WFInput=attach(out(a)), WFRoundMode="Always Round Down",
              WFRoundTo="Ones Place")
    b.math(out(a), "+", var("R"), "S")
    b.endif(g)
    over = b.math(var("S"), "-", var("C"))
    g = b.if_(out(over), GT, number=0)
    b.setvar("R", out(over))
    b.setvar("S", var("C"))
    b.else_(g)
    b.number(0, "R")
    b.endif(g)
    off = b.math(var("Repeat Index"), "-", 1)
    off = b.math(out(off), "×", var("INTERVAL"))
    st = b.adjust_date(var("Base"), "Add", out(off), "min")
    b.setvar("ST", out(st))
    en = b.adjust_date(var("ST"), "Add", var("INTERVAL"), "min")
    b.setvar("EN", out(en))
    g = b.if_(var("S"), GE, number=1)
    b.add("health.quantity.log", "Health Sample",
          WFQuantitySampleType="Steps",
          WFQuantitySampleQuantity=quantity(var("S"), "count"),
          WFQuantitySampleDate=attach(var("ST")),
          WFQuantitySampleEndDate=attach(var("EN")),
          WFSampleEndDate=attach(var("EN")))
    b.math(var("Done"), "+", var("S"), "Done")
    b.endif(g)
    b.end_repeat(r)

    # 履歴と通知
    line = b.add("gettext", "Text", WFTextActionText=text(
        var("DayText"), ",", var("Done"), ",", var("START_H"), ",", var("END_H")))
    b.add("file.append", WFFilePath=HISTORY_PATH, WFInput=attach(out(line)), WFAppendFileWriteMode="Append")
    b.notify(var("DayText"), ": ", var("Done"), " 歩を書き込みました")
    return b.build(accepts_input=True)


# ---------- health-fix 期間 ----------
def build_range():
    b = Builder()
    b.add("comment", WFCommentActionText="開始日〜終了日の各日について health-fix を実行する（書き込み済みの日と未来日はスキップ）。")
    a = b.add("ask", "Provided Input", WFAskActionPrompt="開始日", WFInputType="Date")
    b.setvar("From", out(a))
    a = b.add("ask", "Provided Input", WFAskActionPrompt="終了日", WFInputType="Date")
    b.setvar("To", out(a))
    days = b.add("gettimebetweendates", "Time Between Dates", WFInput=attach(var("To")),
                 WFTimeUntilFromDate=attach(var("From")), WFTimeUntilUnit="Days")
    cnt = b.math(out(days), "+", 1)
    r = b.repeat(out(cnt))
    off = b.math(var("Repeat Index"), "-", 1)
    d = b.adjust_date(var("From"), "Add", out(off), "days")
    b.setvar("D", out(d))
    past = b.add("gettimebetweendates", "Time Between Dates", WFInput=attach({"Type": "CurrentDate"}),
                 WFTimeUntilFromDate=attach(var("D")), WFTimeUntilUnit="Days")
    g = b.if_(out(past), GE, number=0)
    f = b.add("format.date", "Formatted Date", WFDateFormatStyle="Custom", WFDateFormat="yyyy-MM-dd",
              WFTimeFormatStyle="None", WFDate=attach(var("D")))
    b.add("runworkflow", WFWorkflowName=MAIN_NAME,
          WFWorkflow={"workflowName": MAIN_NAME, "isSelf": False},
          WFInput=attach(out(f)), WFShowWorkflow=False)
    b.endif(g)
    b.end_repeat(r)
    return b.build()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, wf in ((MAIN_NAME, build_main()), (RANGE_NAME, build_range())):
        path = os.path.join(OUT_DIR, f"{name}.unsigned.shortcut")
        with open(path, "wb") as fp:
            plistlib.dump(wf, fp, fmt=plistlib.FMT_BINARY)
        print("wrote", path)


if __name__ == "__main__":
    main()
