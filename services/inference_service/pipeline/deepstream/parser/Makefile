# Builds libnvds_yolo_parser.so, loaded by nvinferserver via custom_lib.
DS_ROOT ?= /opt/nvidia/deepstream/deepstream
CUDA_ROOT ?= /usr/local/cuda

libnvds_yolo_parser.so: yolo_parser.cpp
	g++ -O2 -Wall -std=c++17 -shared -fPIC \
		-I$(DS_ROOT)/sources/includes -I$(CUDA_ROOT)/include $< -o $@

clean:
	rm -f libnvds_yolo_parser.so

.PHONY: clean
