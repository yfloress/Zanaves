# Comandos de Zanaves.

# Uso diario: usa NER si .venv existe, si no solo regex.
run:
	GSK_RENDERER=cairo python3 app/zanaves.py

# Suite de tests.
test:
	python3 -m unittest discover -s tests

# Instalacion completa (launcher + escritorio + icono + NER si hay uv).
install:
	./install.sh

# Quita launcher, escritorio e icono.
uninstall:
	./install.sh --uninstall
