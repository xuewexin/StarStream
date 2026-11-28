"""
StarStream - Qt Built-in Controls & Context Menu Translator
为 Qt 内置输入框右键菜单 (撤销/重做/剪切/复制/粘贴/删除/全选) 及标准弹窗按钮提供 10 国语言本地化
"""
import os
from PyQt5.QtCore import QTranslator, QLibraryInfo

QT_STANDARD_TRANSLATIONS = {
    "zh_CN": {
        "&Undo": "撤销", "Undo": "撤销",
        "&Redo": "重做", "Redo": "重做",
        "Cu&t": "剪切", "Cut": "剪切",
        "&Copy": "复制", "Copy": "复制",
        "&Paste": "粘贴", "Paste": "粘贴",
        "Delete": "删除", "&Delete": "删除", "Clear": "清空",
        "Select All": "全选", "&Select All": "全选",
        "&Copy Link Location": "复制链接地址", "Copy &Link Location": "复制链接地址",
        "&Step up": "增加", "Step &down": "减少",
        "OK": "确定", "&OK": "确定",
        "Cancel": "取消", "&Cancel": "取消",
        "Yes": "是", "&Yes": "是",
        "No": "否", "&No": "否",
        "Yes to &All": "全部是", "N&o to All": "全部否",
        "Close": "关闭", "&Close": "关闭",
        "Save": "保存", "&Save": "保存",
        "Open": "打开", "&Open": "打开",
        "Apply": "应用", "&Apply": "应用",
        "Reset": "重置", "&Reset": "重置",
        "Discard": "放弃", "&Discard": "放弃",
        "Abort": "中止", "&Abort": "中止",
        "Retry": "重试", "&Retry": "重试",
        "Ignore": "忽略", "&Ignore": "忽略",
        "Help": "帮助", "&Help": "帮助",
        "Restore Defaults": "恢复默认",
        "Show Details...": "显示详细信息...", "Hide Details...": "隐藏详细信息...",
        "Look in:": "查找范围:", "File &name:": "文件名:", "Files of type:": "文件类型:",
        "Directory:": "目录:", "Find Directory": "选择目录", "Choose": "选择",
        "New Folder": "新建文件夹", "All Files (*)": "所有文件 (*)",
    },
    "zh_TW": {
        "&Undo": "復原", "Undo": "復原",
        "&Redo": "重做", "Redo": "重做",
        "Cu&t": "剪下", "Cut": "剪下",
        "&Copy": "複製", "Copy": "複製",
        "&Paste": "貼上", "Paste": "貼上",
        "Delete": "刪除", "&Delete": "刪除", "Clear": "清空",
        "Select All": "全選", "&Select All": "全選",
        "&Copy Link Location": "複製連結網址", "Copy &Link Location": "複製連結網址",
        "&Step up": "遞增", "Step &down": "遞減",
        "OK": "確定", "&OK": "確定",
        "Cancel": "取消", "&Cancel": "取消",
        "Yes": "是", "&Yes": "是",
        "No": "否", "&No": "否",
        "Yes to &All": "全部皆是", "N&o to All": "全部皆否",
        "Close": "關閉", "&Close": "關閉",
        "Save": "儲存", "&Save": "儲存",
        "Open": "開啟", "&Open": "開啟",
        "Apply": "套用", "&Apply": "套用",
        "Reset": "重設", "&Reset": "重設",
        "Discard": "捨棄", "&Discard": "捨棄",
        "Abort": "中止", "&Abort": "中止",
        "Retry": "重試", "&Retry": "重試",
        "Ignore": "忽略", "&Ignore": "忽略",
        "Help": "說明", "&Help": "說明",
        "Restore Defaults": "恢復預設值",
        "Show Details...": "顯示詳細資料...", "Hide Details...": "隱藏詳細資料...",
        "Look in:": "尋找範圍:", "File &name:": "檔案名稱:", "Files of type:": "檔案類型:",
        "Directory:": "目錄:", "Find Directory": "選擇目錄", "Choose": "選擇",
        "New Folder": "新增資料夾", "All Files (*)": "所有檔案 (*)",
    },
    "en_US": {
        "&Undo": "Undo", "Undo": "Undo",
        "&Redo": "Redo", "Redo": "Redo",
        "Cu&t": "Cut", "Cut": "Cut",
        "&Copy": "Copy", "Copy": "Copy",
        "&Paste": "Paste", "Paste": "Paste",
        "Delete": "Delete", "&Delete": "Delete", "Clear": "Clear",
        "Select All": "Select All", "&Select All": "Select All",
        "&Copy Link Location": "Copy Link Location", "Copy &Link Location": "Copy Link Location",
        "&Step up": "Step up", "Step &down": "Step down",
        "OK": "OK", "&OK": "OK",
        "Cancel": "Cancel", "&Cancel": "Cancel",
        "Yes": "Yes", "&Yes": "Yes",
        "No": "No", "&No": "No",
        "Close": "Close", "&Close": "Close",
        "Save": "Save", "&Save": "Save",
        "Open": "Open", "&Open": "Open",
        "Apply": "Apply", "&Apply": "Apply",
    },
    "ja_JP": {
        "&Undo": "元に戻す", "Undo": "元に戻す",
        "&Redo": "やり直し", "Redo": "やり直し",
        "Cu&t": "切り取り", "Cut": "切り取り",
        "&Copy": "コピー", "Copy": "コピー",
        "&Paste": "貼り付け", "Paste": "貼り付け",
        "Delete": "削除", "&Delete": "削除", "Clear": "クリア",
        "Select All": "すべて選択", "&Select All": "すべて選択",
        "&Copy Link Location": "リンクのアドレスをコピー", "Copy &Link Location": "リンクのアドレスをコピー",
        "&Step up": "増加", "Step &down": "減少",
        "OK": "OK", "&OK": "OK",
        "Cancel": "キャンセル", "&Cancel": "キャンセル",
        "Yes": "はい", "&Yes": "はい",
        "No": "いいえ", "&No": "いいえ",
        "Close": "閉じる", "&Close": "閉じる",
        "Save": "保存", "&Save": "保存",
        "Open": "開く", "&Open": "開く",
        "Apply": "適用", "&Apply": "適用",
        "Reset": "リセット", "&Reset": "リセット",
        "Discard": "破棄", "&Discard": "破棄",
        "Abort": "中止", "&Abort": "中止",
        "Retry": "再試行", "&Retry": "再試行",
        "Ignore": "無視", "&Ignore": "無視",
        "Help": "ヘルプ", "&Help": "ヘルプ",
        "New Folder": "新しいフォルダ", "Choose": "選択",
    },
    "ko_KR": {
        "&Undo": "실행 취소", "Undo": "실행 취소",
        "&Redo": "다시 실행", "Redo": "다시 실행",
        "Cu&t": "잘라내기", "Cut": "잘라내기",
        "&Copy": "복사", "Copy": "복사",
        "&Paste": "붙여넣기", "Paste": "붙여넣기",
        "Delete": "삭제", "&Delete": "삭제", "Clear": "지우기",
        "Select All": "모두 선택", "&Select All": "모두 선택",
        "&Copy Link Location": "링크 주소 복사", "Copy &Link Location": "링크 주소 복사",
        "&Step up": "올리기", "Step &down": "내리기",
        "OK": "확인", "&OK": "확인",
        "Cancel": "취소", "&Cancel": "취소",
        "Yes": "예", "&Yes": "예",
        "No": "아니요", "&No": "아니요",
        "Close": "닫기", "&Close": "닫기",
        "Save": "저장", "&Save": "저장",
        "Open": "열기", "&Open": "열기",
        "Apply": "적용", "&Apply": "적용",
        "Reset": "초기화", "&Reset": "초기화",
        "Discard": "버리기", "&Discard": "버리기",
        "Abort": "중단", "&Abort": "중단",
        "Retry": "다시 시도", "&Retry": "다시 시도",
        "Ignore": "무시", "&Ignore": "무시",
        "Help": "도움말", "&Help": "도움말",
        "New Folder": "새 폴더", "Choose": "선택",
    },
    "fr_FR": {
        "&Undo": "Annuler", "Undo": "Annuler",
        "&Redo": "Rétablir", "Redo": "Rétablir",
        "Cu&t": "Couper", "Cut": "Couper",
        "&Copy": "Copier", "Copy": "Copier",
        "&Paste": "Coller", "Paste": "Coller",
        "Delete": "Supprimer", "&Delete": "Supprimer", "Clear": "Effacer",
        "Select All": "Tout sélectionner", "&Select All": "Tout sélectionner",
        "&Copy Link Location": "Copier l'adresse du lien", "Copy &Link Location": "Copier l'adresse du lien",
        "&Step up": "Augmenter", "Step &down": "Diminuer",
        "OK": "OK", "&OK": "OK",
        "Cancel": "Annuler", "&Cancel": "Annuler",
        "Yes": "Oui", "&Yes": "Oui",
        "No": "Non", "&No": "Non",
        "Close": "Fermer", "&Close": "Fermer",
        "Save": "Enregistrer", "&Save": "Enregistrer",
        "Open": "Ouvrir", "&Open": "Ouvrir",
        "Apply": "Appliquer", "&Apply": "Appliquer",
        "Reset": "Réinitialiser", "&Reset": "Réinitialiser",
        "Discard": "Ignorer", "&Discard": "Ignorer",
        "Retry": "Réessayer", "&Retry": "Réessayer",
        "Help": "Aide", "&Help": "Aide",
        "New Folder": "Nouveau dossier", "Choose": "Choisir",
    },
    "de_DE": {
        "&Undo": "Rückgängig", "Undo": "Rückgängig",
        "&Redo": "Wiederholen", "Redo": "Wiederholen",
        "Cu&t": "Ausschneiden", "Cut": "Ausschneiden",
        "&Copy": "Kopieren", "Copy": "Kopieren",
        "&Paste": "Einfügen", "Paste": "Einfügen",
        "Delete": "Löschen", "&Delete": "Löschen", "Clear": "Leeren",
        "Select All": "Alles auswählen", "&Select All": "Alles auswählen",
        "&Copy Link Location": "Link-Adresse kopieren", "Copy &Link Location": "Link-Adresse kopieren",
        "&Step up": "Erhöhen", "Step &down": "Verringern",
        "OK": "OK", "&OK": "OK",
        "Cancel": "Abbrechen", "&Cancel": "Abbrechen",
        "Yes": "Ja", "&Yes": "Ja",
        "No": "Nein", "&No": "Nein",
        "Close": "Schließen", "&Close": "Schließen",
        "Save": "Speichern", "&Save": "Speichern",
        "Open": "Öffnen", "&Open": "Öffnen",
        "Apply": "Anwenden", "&Apply": "Anwenden",
        "Reset": "Zurücksetzen", "&Reset": "Zurücksetzen",
        "Discard": "Verwerfen", "&Discard": "Verwerfen",
        "Retry": "Wiederholen", "&Retry": "Wiederholen",
        "Help": "Hilfe", "&Help": "Hilfe",
        "New Folder": "Neuer Ordner", "Choose": "Auswählen",
    },
    "es_ES": {
        "&Undo": "Deshacer", "Undo": "Deshacer",
        "&Redo": "Rehacer", "Redo": "Rehacer",
        "Cu&t": "Cortar", "Cut": "Cortar",
        "&Copy": "Copiar", "Copy": "Copiar",
        "&Paste": "Pegar", "Paste": "Pegar",
        "Delete": "Eliminar", "&Delete": "Eliminar", "Clear": "Limpiar",
        "Select All": "Seleccionar todo", "&Select All": "Seleccionar todo",
        "&Copy Link Location": "Copiar dirección del enlace", "Copy &Link Location": "Copiar dirección del enlace",
        "&Step up": "Subir", "Step &down": "Bajar",
        "OK": "Aceptar", "&OK": "Aceptar",
        "Cancel": "Cancelar", "&Cancel": "Cancelar",
        "Yes": "Sí", "&Yes": "Sí",
        "No": "No", "&No": "No",
        "Close": "Cerrar", "&Close": "Cerrar",
        "Save": "Guardar", "&Save": "Guardar",
        "Open": "Abrir", "&Open": "Abrir",
        "Apply": "Aplicar", "&Apply": "Aplicar",
        "Reset": "Restablecer", "&Reset": "Restablecer",
        "Discard": "Descartar", "&Discard": "Descartar",
        "Retry": "Reintentar", "&Retry": "Reintentar",
        "Help": "Ayuda", "&Help": "Ayuda",
        "New Folder": "Nueva carpeta", "Choose": "Elegir",
    },
    "ru_RU": {
        "&Undo": "Отменить", "Undo": "Отменить",
        "&Redo": "Повторить", "Redo": "Повторить",
        "Cu&t": "Вырезать", "Cut": "Вырезать",
        "&Copy": "Копировать", "Copy": "Копировать",
        "&Paste": "Вставить", "Paste": "Вставить",
        "Delete": "Удалить", "&Delete": "Удалить", "Clear": "Очистить",
        "Select All": "Выделить всё", "&Select All": "Выделить всё",
        "&Copy Link Location": "Копировать адрес ссылки", "Copy &Link Location": "Копировать адрес ссылки",
        "&Step up": "Увеличить", "Step &down": "Уменьшить",
        "OK": "ОК", "&OK": "ОК",
        "Cancel": "Отмена", "&Cancel": "Отмена",
        "Yes": "Да", "&Yes": "Да",
        "No": "Нет", "&No": "Нет",
        "Close": "Закрыть", "&Close": "Закрыть",
        "Save": "Сохранить", "&Save": "Сохранить",
        "Open": "Открыть", "&Open": "Открыть",
        "Apply": "Применить", "&Apply": "Применить",
        "Reset": "Сбросить", "&Reset": "Сбросить",
        "Discard": "Отклонить", "&Discard": "Отклонить",
        "Retry": "Повторить", "&Retry": "Повторить",
        "Help": "Справка", "&Help": "Справка",
        "New Folder": "Новая папка", "Choose": "Выбрать",
    },
    "pt_BR": {
        "&Undo": "Desfazer", "Undo": "Desfazer",
        "&Redo": "Refazer", "Redo": "Refazer",
        "Cu&t": "Recortar", "Cut": "Recortar",
        "&Copy": "Copiar", "Copy": "Copiar",
        "&Paste": "Colar", "Paste": "Colar",
        "Delete": "Excluir", "&Delete": "Excluir", "Clear": "Limpar",
        "Select All": "Selecionar tudo", "&Select All": "Selecionar tudo",
        "&Copy Link Location": "Copiar endereço do link", "Copy &Link Location": "Copiar endereço do link",
        "&Step up": "Aumentar", "Step &down": "Diminuir",
        "OK": "OK", "&OK": "OK",
        "Cancel": "Cancelar", "&Cancel": "Cancelar",
        "Yes": "Sim", "&Yes": "Sim",
        "No": "Não", "&No": "Não",
        "Close": "Fechar", "&Close": "Fechar",
        "Save": "Salvar", "&Save": "Salvar",
        "Open": "Abrir", "&Open": "Abrir",
        "Apply": "Aplicar", "&Apply": "Aplicar",
        "Reset": "Redefinir", "&Reset": "Redefinir",
        "Discard": "Descartar", "&Discard": "Descartar",
        "Retry": "Tentar novamente", "&Retry": "Tentar novamente",
        "Help": "Ajuda", "&Help": "Ajuda",
        "New Folder": "Nova pasta", "Choose": "Escolher",
    },
}

_QM_FILE_MAP = {
    "zh_TW": "qtbase_zh_TW.qm",
    "en_US": "qtbase_en.qm",
    "ja_JP": "qtbase_ja.qm",
    "ko_KR": "qtbase_ko.qm",
    "fr_FR": "qtbase_fr.qm",
    "de_DE": "qtbase_de.qm",
    "es_ES": "qtbase_es.qm",
    "ru_RU": "qtbase_ru.qm",
}

_ACTIVE_CUSTOM_TR = None
_ACTIVE_QM_TR = None


class StarStreamQtTranslator(QTranslator):
    def __init__(self, lang_code="zh_CN", parent=None):
        super().__init__(parent)
        self.lang_code = lang_code if lang_code in QT_STANDARD_TRANSLATIONS else "zh_CN"

    def translate(self, context, sourceText, disambiguation=None, n=-1):
        # Preserve Qt shortcut strings (Ctrl+Z / Ctrl+C / etc.) cleanly
        if context == "QShortcut" or not sourceText:
            return None
        table = QT_STANDARD_TRANSLATIONS.get(self.lang_code, QT_STANDARD_TRANSLATIONS["zh_CN"])
        if sourceText in table:
            return table[sourceText]
        stripped = sourceText.replace("&", "")
        if stripped in table:
            return table[stripped]
        return None


def install_qt_translator(app, lang_code="zh_CN"):
    """为 QApplication 安装与当前语言同步的 Qt 标准控件翻译器"""
    global _ACTIVE_CUSTOM_TR, _ACTIVE_QM_TR
    if app is None:
        return

    if _ACTIVE_CUSTOM_TR is not None:
        try:
            app.removeTranslator(_ACTIVE_CUSTOM_TR)
        except Exception:
            pass
        _ACTIVE_CUSTOM_TR = None

    if _ACTIVE_QM_TR is not None:
        try:
            app.removeTranslator(_ACTIVE_QM_TR)
        except Exception:
            pass
        _ACTIVE_QM_TR = None

    # 1. 先安装官方 qtbase_*.qm 作为补充兜底
    qm_name = _QM_FILE_MAP.get(lang_code)
    if qm_name:
        try:
            t_dir = QLibraryInfo.location(QLibraryInfo.TranslationsPath)
            qm_path = os.path.join(t_dir, qm_name)
            if os.path.isfile(qm_path):
                qm_tr = QTranslator(app)
                if qm_tr.load(qm_path):
                    app.installTranslator(qm_tr)
                    _ACTIVE_QM_TR = qm_tr
        except Exception:
            pass

    # 2. 最后安装自定义全覆盖翻译器（Qt 最后安装的 Translator 优先匹配），彻底确保 10 国语言无遗漏
    custom_tr = StarStreamQtTranslator(lang_code, app)
    app.installTranslator(custom_tr)
    _ACTIVE_CUSTOM_TR = custom_tr
