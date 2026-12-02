TEST=test.jpl

.PHONY: all setup activate run compile clean

all: setup

setup:
	./scripts/setup.sh

activate:
	@printf '%s\n' 'Run this in your current shell:' '  . venv/bin/activate'

compile:
	venv/bin/python -m py_compile src/compiler.py

run:
	venv/bin/python src/compiler.py $(FLAGS) $(TEST)

test2:
	@echo "Running tests for HW2..."
	make -C ./grader test-hw2 PART=all DIR=../

test3:
	@echo "Running tests for HW3..."
	make -C ./grader test-hw3 PART=all DIR=../

test4:
	@echo "Running tests for HW4..."
	make -C ./grader test-hw4 PART=all DIR=../

test5:
	@echo "Running tests for HW5..."
	make -C ./grader test-hw5 PART=all DIR=../

test6:
	@echo "Running tests for HW6..."
	make -C ./grader test-hw6 PART=all DIR=../

test7:
	@echo "Running tests for HW7..."
	make -C ./grader test-hw7 PART=all DIR=../

testall:
	@echo "Running tests from HW2-7..."
	make -C ./grader test-hw2 PART=all DIR=../
	make -C ./grader test-hw3 PART=all DIR=../
	make -C ./grader test-hw4 PART=all DIR=../
	make -C ./grader test-hw5 PART=all DIR=../
	make -C ./grader test-hw6 PART=all DIR=../
	make -C ./grader test-hw7 PART=all DIR=../

clean:
	@find . -type f -name '*.jpl' -print | while IFS= read -r source; do \
		output=$${source%.jpl}; \
		for artifact in "$$output" "$$output.ll" "$$output.bc" "$$output.o"; do \
			[ ! -d "$$artifact" ] && rm -f "$$artifact"; \
		done; \
		[ ! -d "$$output.gpu" ] || [ ! -f "$$output.gpu/manifest.json" ] || rm -rf "$$output.gpu"; \
	done
	rm -rf build gpu/build libpng-1.6.43
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	@if [ -d runtime ]; then $(MAKE) -C runtime fullclean; fi
