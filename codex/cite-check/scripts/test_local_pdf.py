"""Exercise extraction over a real subprocess pipe without requiring pdftotext."""
import selectors
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import local_sources


class PdfPipeTests(unittest.TestCase):
    def extract(self, script, *, full=False, short_deadline=False):
        workers = set(threading.enumerate())
        child = subprocess.Popen([sys.executable, '-c', script], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
        try:
            with (patch.object(local_sources.shutil, 'which', return_value='pdftotext'),
                  patch.object(local_sources.subprocess, 'Popen', return_value=child),
                  patch.object(selectors, 'DefaultSelector', side_effect=OSError('socket only')),
                  patch.object(local_sources, 'time', wraps=time) as clock):
                if short_deadline:
                    # Leave 100 ms for the pipe read without changing subprocess clocks.
                    clock.monotonic.side_effect = iter([0, 119.9])
                return local_sources.pdf_text('fake.pdf', full)
        finally:
            try:
                self.assertIsNotNone(child.returncode)
                self.assertTrue(child.stdout.closed)
                self.assertFalse(set(threading.enumerate()) - workers)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
                child.stdout.close()

    def test_stalled_writer(self):
        with self.assertRaisesRegex(ValueError, '^PDF extraction timed out$'):
            self.extract('import time; time.sleep(10)', short_deadline=True)

    def test_byte_limits(self):
        for full, limit in [(False, local_sources.MAX_PREVIEW_BYTES),
                            (True, local_sources.MAX_TEXT_BYTES)]:
            with self.subTest(full=full):
                script = f"import sys; sys.stdout.buffer.write(bytes([195, 169]) * {limit // 2})"
                self.assertEqual(self.extract(script, full=full), 'é' * (limit // 2))
                with self.assertRaisesRegex(ValueError, '^extracted size limit exceeded$'):
                    self.extract(script + "; sys.stdout.buffer.write(b'x'); sys.stdout.buffer.flush(); "
                                 "import time; time.sleep(10)", full=full)


if __name__ == '__main__':
    unittest.main()
