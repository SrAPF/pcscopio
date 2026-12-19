"""Made-up printers for the screenshots, with the shape of pcscopio.printer.look()."""
import time

from pcscopio.printer import _job, _printer


def look():
    now = time.time()
    return {
        "system": "windows", "service": "running", "service_start": "automatic", "default": "Canon TS5100 series",
        "managed": True, "slow": False, "tool": True,
        "printers": [
            _printer("Canon TS5100 series", port="WSD-5f1e2a3b-6c7d-4e8f-9a0b-1c2d3e4f5a6b", network=True,
                     driver="Canon TS5100 series", default=True, waiting=2,
                     jobs=[_job("Boarding pass.pdf", "alex", now - 26 * 60, True, False),
                           _job("Invoice March.docx", "alex", now - 4 * 60, False, False)]),
            _printer("Brother HL-L2350DW", port="USB001", driver="Brother HL-L2350D series", problems=["paused"]),
            _printer("Microsoft Print to PDF", port="PORTPROMPT:", driver="Microsoft Print To PDF", virtual=True),
            _printer("OneNote (Desktop)", port="nul:", driver="Send to Microsoft OneNote 16 Driver", virtual=True),
        ]}
