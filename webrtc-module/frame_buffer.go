package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"sync"
	"unsafe"
)

type FrameBuffer struct {
	// Receiving
	m                 sync.RWMutex
	incomplete_frames map[uint32]*ReceivedFrame
	complete_frames   []*ReceivedFrame
	frameCounter      uint32
}

type PacketHeader struct {
	Framenr     uint32
	Framelen    uint32
	Frameoffset uint32
	Packetlen   uint32
}

var PACKET_HEADER_SIZE = uint32(unsafe.Sizeof(PacketHeader{}))

func NewFrameBuffer() *FrameBuffer {
	return &FrameBuffer{sync.RWMutex{}, make(map[uint32]*ReceivedFrame), make([]*ReceivedFrame, 0), 0}
}

func (fc *FrameBuffer) processPacket(packet_data []byte) {
	var p PacketHeader
	bufBinary := bytes.NewBuffer(packet_data[:PACKET_HEADER_SIZE])
	err := binary.Read(bufBinary, binary.LittleEndian, &p)
	if err != nil {
		panic(err)
	}

	fc.m.Lock()
	_, exists := fc.incomplete_frames[p.Framenr]
	if !exists {
		r := NewReceivedFrame(p.Framelen, p.Framenr)
		fc.incomplete_frames[p.Framenr] = r
	}
	value := fc.incomplete_frames[p.Framenr]

	// fmt.Printf("[Go] Packet %d %d %d %d\n", p.Framenr, p.Framelen, p.Frameoffset, p.Packetlen)
	// fc.incomplete_frames[p.Framenr].Insert(packet_data[PACKET_HEADER_SIZE:PACKET_HEADER_SIZE+p.Packetlen], p.Frameoffset)
	copy(value.data[p.Frameoffset:p.Frameoffset+p.Packetlen], packet_data[PACKET_HEADER_SIZE:PACKET_HEADER_SIZE+p.Packetlen])
	value.currentSize = value.currentSize + p.Packetlen
	fc.incomplete_frames[p.Framenr] = value

	if value.currentSize == value.framelen {
		if p.Framenr%100 == 0 {
			println("FRAME ", p.Framenr, " COMPLETE")
		}
		fc.complete_frames = append(fc.complete_frames, value)
		delete(fc.incomplete_frames, p.Framenr)
	}
	fc.m.Unlock()
}

func (fc *FrameBuffer) nextFrameSize() uint32 {
	fc.m.Lock()
	defer fc.m.Unlock()

	if len(fc.complete_frames) == 0 {
		return 0
	}
	data_size := fc.complete_frames[0].framelen
	return data_size
}

func (fc *FrameBuffer) nextFrameNr() uint32 {
	fc.m.Lock()
	defer fc.m.Unlock()

	if len(fc.complete_frames) == 0 {
		return 0
	}
	data_framenr := fc.complete_frames[0].framenr
	return data_framenr
}

func (fc *FrameBuffer) nextFrame() []byte {
	fc.m.Lock()
	defer fc.m.Unlock()
	if len(fc.complete_frames) == 0 {
		return nil
	}

	data := fc.complete_frames[0].data
	if fc.frameCounter%100 == 0 {
		fmt.Println("SENDING FRAME ", fc.frameCounter, len(fc.complete_frames), len(fc.incomplete_frames))
	}
	fc.complete_frames = fc.complete_frames[1:]
	fc.frameCounter = fc.frameCounter + 1

	// Remove old
	_, exists := fc.incomplete_frames[fc.frameCounter-100]
	if exists {
		delete(fc.incomplete_frames, fc.frameCounter-100)
	}
	return data
}
