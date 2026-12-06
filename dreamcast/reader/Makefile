# FAG Reader for Dreamcast (KallistiOS).  Requires $KOS_BASE (source environ.sh first).
TARGET = fagread.elf
OBJS = fagread.o
KOS_CFLAGS += -O2 -Wall -Wno-unused-function

all: rm-elf $(TARGET)

include $(KOS_BASE)/Makefile.rules

clean: rm-elf
	-rm -f $(OBJS)

rm-elf:
	-rm -f $(TARGET)

$(TARGET): $(OBJS)
	kos-cc -o $(TARGET) $(OBJS)
