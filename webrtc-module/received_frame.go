package main

type ReceivedFrame struct {
	framelen    uint32
	framenr     uint32
	currentSize uint32
	data        []byte
}

func NewReceivedFrame(framelen, framenr uint32) *ReceivedFrame {
	return &ReceivedFrame{
		framelen:    framelen,
		framenr:     framenr,
		currentSize: 0,
		data:        make([]byte, framelen),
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
