package main

type Frame struct {
	ClientID uint32
	FrameLen uint32
	FrameNr  uint32
	FrameIdx uint32
	Data     []byte
}

type ReceivedFrame struct {
	framelen             uint32
	frameidx             uint32
	framenr              uint32
	quality              uint32
	startTimestamp       int64 // Timestamp that start creating the frame. Measured and sent by server
	completeTimestamp    int64 // Timestamp that the client completed the frame. Measured by client
	firstPacketTimestamp int64 // Timestamp that the client received the first packet of the frame. Measured by client
	lastPacketTimestamp  int64 // Timestamp that the client received the last packet of the frame. Measured by client
	currentSize          uint32
	data                 []byte
}

func NewReceivedFrame(framelen, framenr uint32, frameidx uint32, quality uint32, firstPacketTimestamp int64) *ReceivedFrame {
	return &ReceivedFrame{
		framelen:             framelen,
		frameidx:             frameidx,
		framenr:              framenr,
		quality:              quality,
		firstPacketTimestamp: firstPacketTimestamp,
		currentSize:          0,
		data:                 make([]byte, framelen),
	}
}

func (rf *ReceivedFrame) Insert(b []byte, frameoffset uint32) {
	length := uint32(len(b))
	if length == 0 {
		return
	}
	copy(rf.data[frameoffset:frameoffset+length], b)
	rf.currentSize += length
}

func (rf *ReceivedFrame) IsComplete() bool {
	return rf.currentSize >= rf.framelen
}
