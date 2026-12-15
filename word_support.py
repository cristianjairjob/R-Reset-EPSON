"""Use a private Microsoft Word COM instance, without editing source documents."""
from contextlib import contextmanager
from pathlib import Path

class WordUnavailable(RuntimeError):
    pass

@contextmanager
def document(path):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    app = doc = old_links = None
    try:
        try:
            app = win32com.client.DispatchEx("Word.Application")
        except Exception as exc:
            raise WordUnavailable("Microsoft Word no está instalado o no se pudo iniciar por COM. Instale/active Word para imprimir .doc o .docx.") from exc
        app.Visible = False
        app.DisplayAlerts = 0
        app.AutomationSecurity = 3  # msoAutomationSecurityForceDisable
        old_links = app.Options.UpdateLinksAtOpen
        app.Options.UpdateLinksAtOpen = False
        # Read only, no recent files, no automatic link updates or macros.
        # A deliberately invalid password makes protected files fail rather than
        # requesting a password in the hidden automation window.
        doc = app.Documents.Open(FileName=str(Path(path).resolve()),
                                 ConfirmConversions=False, ReadOnly=True,
                                 AddToRecentFiles=False, Visible=False,
                                 PasswordDocument="R-Reset-no-password",
                                 WritePasswordDocument="R-Reset-no-password",
                                 NoEncodingDialog=True)
        yield doc
    finally:
        if doc is not None:
            try:
                doc.Close(SaveChanges=0)
            except Exception:
                pass
        if app is not None:
            if old_links is not None:
                try:
                    app.Options.UpdateLinksAtOpen = old_links
                except Exception:
                    pass
            try:
                app.Quit(SaveChanges=0)
            except Exception:
                pass
        doc = app = None
        pythoncom.CoUninitialize()

def export_pdf(source, destination):
    with document(source) as doc:
        doc.ExportAsFixedFormat(OutputFileName=str(Path(destination).resolve()),
                                ExportFormat=17, OpenAfterExport=False, OptimizeFor=0)
    if not Path(destination).is_file():
        raise RuntimeError("Word no generó el PDF temporal.")

def legacy_excerpt(source, limit=1200):
    with document(source) as doc:
        end = min(int(doc.Content.End), limit)
        return str(doc.Range(Start=0, End=end).Text)


def export_preview_pdf(source, destination):
    """Export only page one; the original file and printer settings stay untouched."""
    with document(source) as doc:
        doc.ExportAsFixedFormat(OutputFileName=str(Path(destination).resolve()),
                                ExportFormat=17, OpenAfterExport=False, OptimizeFor=0,
                                Range=3, From=1, To=1)
    if not Path(destination).is_file():
        raise RuntimeError("Word no generó la página de vista previa.")
