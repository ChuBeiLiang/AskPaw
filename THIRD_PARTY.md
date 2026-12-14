# Third-party components

This portable build includes unmodified runtime components from the installed
CPython and Qt distribution, with their available license metadata in licenses/.
No Windows fonts are redistributed; the app loads fonts installed on Windows.

| Component | Version | License / source |
|---|---|---|
| CPython | 3.12.7 | PSF; https://www.python.org/downloads/source/ |
| PyQt5 | 5.15.10 | GPLv3; https://www.riverbankcomputing.com/software/pyqt/download |
| Qt | 5.15.2 (Conda build) | Qt open-source terms; https://download.qt.io/archive/qt/5.15/5.15.2/ |
| PyQt5-sip | See bundled metadata | SIP license; https://www.riverbankcomputing.com/software/sip/ |
| PyJWT | 2.8.0 | MIT; https://github.com/jpadilla/pyjwt |
| cryptography | 43.0.0 | Apache-2.0 OR BSD-3-Clause; https://github.com/pyca/cryptography |
| certifi | See bundled metadata | MPL-2.0; https://github.com/certifi/python-certifi |
| cffi / pycparser | See bundled metadata | MIT / BSD; https://cffi.readthedocs.io/ |
| Native runtime DLLs | See runtime/ | Original Python/Conda runtime dependencies; unchanged |

The app's OAuth implementation follows OpenAI's documented public local-app
authorization flow. It does not copy a private client ID, use another product's
credentials, read ChatGPT cookies, or call ChatGPT backend-api endpoints.
