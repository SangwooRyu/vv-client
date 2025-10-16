package main

import (
	"bytes"
	"encoding/binary"
	"sync"
	"time"
)

type FrameBuffer struct {
	// Receiving
	m                 sync.RWMutex
	incomplete_frames map[uint32]*ReceivedFrame
	complete_frames   []*ReceivedFrame
	frameCounter      uint32

	last_frame_nr uint32
}

type PacketHeader struct {
	Framenr     uint32
	FrameIdx    uint32
	Quality     uint32
	Timestamp   int64
	Framelen    uint32
	Frameoffset uint32
	Packetlen   uint32
}

type FrameInfo struct {
	Size     uint32  `json:"dsize"`
	FrameNr  uint32  `json:"frame_nr"`
	FrameIdx uint32  `json:"frame_idx"`
	Quality  uint32  `json:"quality"`
	StartTs  int64   `json:"start_ts"`
	EndTs    int64   `json:"end_ts"`
	Bps      float64 `json:"bps"`
}

var PACKET_HEADER_SIZE = uint32(binary.Size(PacketHeader{}))

func NewFrameBuffer() *FrameBuffer {
	return &FrameBuffer{sync.RWMutex{}, make(map[uint32]*ReceivedFrame), make([]*ReceivedFrame, 0), 0, 0}
}

func (fc *FrameBuffer) processPacket(packet_data []byte) {
	processStartTime := time.Now().UnixNano() // Because sometimes bps go to inf when time diff is 0 in millisecond scale
	var p PacketHeader
	bufBinary := bytes.NewBuffer(packet_data[:PACKET_HEADER_SIZE])
	err := binary.Read(bufBinary, binary.LittleEndian, &p)
	if err != nil {
		panic(err)
	}

	fc.m.Lock()
	_, exists := fc.incomplete_frames[p.Framenr]
	if !exists {
		r := NewReceivedFrame(p.Framelen, p.Framenr, p.FrameIdx, p.Quality, processStartTime)
		fc.incomplete_frames[p.Framenr] = r
	}
	value := fc.incomplete_frames[p.Framenr]

	// fmt.Printf("[Client] Packet %d %d %d %d %d %d\n", p.Framenr, p.FrameIdx, p.Timestamp, p.Framelen, p.Frameoffset, p.Packetlen)
	// fc.incomplete_frames[p.Framenr].Insert(packet_data[PACKET_HEADER_SIZE:PACKET_HEADER_SIZE+p.Packetlen], p.Frameoffset)
	copy(value.data[p.Frameoffset:p.Frameoffset+p.Packetlen], packet_data[PACKET_HEADER_SIZE:PACKET_HEADER_SIZE+p.Packetlen])
	value.currentSize = value.currentSize + p.Packetlen
	fc.incomplete_frames[p.Framenr] = value

	if value.currentSize == value.framelen {
		now := time.Now().UnixMilli()
		value.startTimestamp = p.Timestamp
		value.completeTimestamp = now
		value.lastPacketTimestamp = processStartTime
		fc.last_frame_nr = value.framenr
		fc.complete_frames = append(fc.complete_frames, value)
		delete(fc.incomplete_frames, p.Framenr)
	}
	fc.m.Unlock()
}

func (fc *FrameBuffer) nextFrameInfo() FrameInfo {
	fc.m.Lock()
	defer fc.m.Unlock()

	f := FrameInfo{0, 0, 0, 0, 0, 0, 0}

	if len(fc.complete_frames) == 0 {
		return f
	}
	data_size := fc.complete_frames[0].framelen
	data_framenr := fc.complete_frames[0].framenr
	data_frameidx := fc.complete_frames[0].frameidx
	data_quality := fc.complete_frames[0].quality
	data_bps := 0.0

	time_diff := fc.complete_frames[0].lastPacketTimestamp - fc.complete_frames[0].firstPacketTimestamp
	if time_diff > 0.0 {
		data_bps = 1000.0 * 1000000.0 * float64(data_size*8) / float64(fc.complete_frames[0].lastPacketTimestamp-fc.complete_frames[0].firstPacketTimestamp)
	}

	f.Size = data_size
	f.FrameNr = data_framenr
	f.FrameIdx = data_frameidx
	f.Quality = data_quality
	f.StartTs = fc.complete_frames[0].startTimestamp
	f.EndTs = fc.complete_frames[0].completeTimestamp
	f.Bps = data_bps

	return f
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

func (fc *FrameBuffer) nextFrameIdx() uint32 {
	fc.m.Lock()
	defer fc.m.Unlock()

	if len(fc.complete_frames) == 0 {
		return 0
	}
	data_frameidx := fc.complete_frames[0].frameidx
	return data_frameidx
}

func (fc *FrameBuffer) nextFrameStartTS() int64 {
	fc.m.Lock()
	defer fc.m.Unlock()

	if len(fc.complete_frames) == 0 {
		return 0
	}
	ts := fc.complete_frames[0].startTimestamp
	return ts
}

func (fc *FrameBuffer) nextFrameEndTS() int64 {
	fc.m.Lock()
	defer fc.m.Unlock()

	if len(fc.complete_frames) == 0 {
		return 0
	}
	ts := fc.complete_frames[0].completeTimestamp
	return ts
}

func (fc *FrameBuffer) nextFrame() []byte {
	fc.m.Lock()
	defer fc.m.Unlock()
	if len(fc.complete_frames) == 0 {
		return nil
	}

	data := fc.complete_frames[0].data
	framenr := fc.complete_frames[0].framenr
	fc.complete_frames = fc.complete_frames[1:]
	fc.frameCounter = fc.frameCounter + 1

	// Remove old
	_, exists := fc.incomplete_frames[framenr-100]
	if exists {
		delete(fc.incomplete_frames, framenr-100)
	}
	return data
}

func (fc *FrameBuffer) lastCompleteFrameNr() uint32 {
	return fc.last_frame_nr
}

func (fc *FrameBuffer) getBufferSize() uint32 {
	fc.m.Lock()
	defer fc.m.Unlock()

	length := len(fc.complete_frames)

	return uint32(length)
}

func (fc *FrameBuffer) clearUntil(frame_nr uint32) {
	fc.m.Lock()
	defer fc.m.Unlock()

	n := 0
	for i := range fc.complete_frames {
		if fc.complete_frames[i].framenr >= frame_nr {
			fc.complete_frames[n] = fc.complete_frames[i]
			n++
		}
	}
}

func (fc *FrameBuffer) clear() {
	fc.m.Lock()
	defer fc.m.Unlock()

	clear(fc.complete_frames)
	clear(fc.incomplete_frames)
	fc.frameCounter = 0
}
