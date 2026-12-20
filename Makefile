PREFIX ?= /usr/local
APPDIR = $(PREFIX)/lib/purex
SESSIONDIR ?= $(PREFIX)/share/xsessions

.PHONY: preview test install

preview:
	./preview

test:
	python3 -B -m unittest discover -s tests
	xvfb-run -a -s '-screen 0 1100x750x24' dbus-run-session -- ./tests/session.sh
	xvfb-run -a -s '-screen 0 1100x750x24' dbus-run-session -- ./tests/desktop.sh
	xvfb-run -a -s '-screen 0 1100x750x24' dbus-run-session -- sh tests/sides.sh
	xvfb-run -a -s '-screen 0 1100x750x24' dbus-run-session -- python3 -B tests/apps.py

install:
	install -d "$(DESTDIR)$(APPDIR)" "$(DESTDIR)$(PREFIX)/bin" "$(DESTDIR)$(SESSIONDIR)"
	install -m 644 *.py style.css manager-alerts.css "$(DESTDIR)$(APPDIR)"
	install -m 755 purex "$(DESTDIR)$(APPDIR)"
	ln -sfn "$(APPDIR)/purex" "$(DESTDIR)$(PREFIX)/bin/purex"
	sed 's|@PREFIX@|$(PREFIX)|g' purex.desktop.in > "$(DESTDIR)$(SESSIONDIR)/purex.desktop"
