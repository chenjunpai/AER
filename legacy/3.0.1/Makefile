CC ?= cc
CFLAGS ?= -std=c99 -Wall -Wextra -O3
all: aer_nc/libaer.so
aer_nc/libaer.so: aer_nc/aer.c aer_nc/aer.h
	$(CC) $(CFLAGS) -fPIC -shared $< -o $@
check: all
	python3 -m aer_nc.codec
	python3 -m unittest discover -s tests -v
clean:
	rm -f aer_nc/libaer.so
.PHONY: all check clean
