package main

import (
	"C"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"sync"
	"time"

	"github.com/pion/interceptor"
	"github.com/pion/interceptor/pkg/nack"
	"github.com/pion/interceptor/pkg/twcc"
	"github.com/pion/sdp/v3"
	"github.com/pion/webrtc/v3"
)
import "unsafe"

const (
	Idle     int = 0
	Hello    int = 1
	Offer    int = 2
	Answer   int = 3
	Ready    int = 4
	Finished int = 5
)

var api *webrtc.API
var peerConnection *webrtc.PeerConnection
var wsHandler *WebsocketHandler

var frameBuffer *FrameBuffer

var state = Idle

//export connect
func connect(server_addr_c *C.char) bool {
	fmt.Println("Initializing WebRTC Module")
	frameBuffer = NewFrameBuffer()

	server_addr := C.GoString(server_addr_c)
	setWebRTC(server_addr)

	return true
}

func setWebRTC(server_address string) bool {
	settingEngine := webrtc.SettingEngine{}
	i := &interceptor.Registry{}
	m := &webrtc.MediaEngine{}
	if err := m.RegisterDefaultCodecs(); err != nil {
		panic(err)
	}
	videoRTCPFeedback := []webrtc.RTCPFeedback{
		{Type: "goog-remb", Parameter: ""},
		{Type: "ccm", Parameter: "fir"},
		{Type: "nack", Parameter: ""},
		{Type: "nack", Parameter: "pli"},
	}

	codecCapability := webrtc.RTPCodecCapability{
		MimeType:     "video/pcm",
		ClockRate:    90000,
		Channels:     0,
		SDPFmtpLine:  "",
		RTCPFeedback: videoRTCPFeedback,
	}

	if err := m.RegisterCodec(webrtc.RTPCodecParameters{
		RTPCodecCapability: codecCapability,
		PayloadType:        5,
	}, webrtc.RTPCodecTypeVideo); err != nil {
		panic(err)
	}

	m.RegisterFeedback(webrtc.RTCPFeedback{Type: "nack"}, webrtc.RTPCodecTypeVideo)
	m.RegisterFeedback(webrtc.RTCPFeedback{Type: "nack", Parameter: "pli"}, webrtc.RTPCodecTypeVideo)
	m.RegisterFeedback(webrtc.RTCPFeedback{Type: webrtc.TypeRTCPFBTransportCC}, webrtc.RTPCodecTypeVideo)
	if err := m.RegisterHeaderExtension(webrtc.RTPHeaderExtensionCapability{URI: sdp.TransportCCURI}, webrtc.RTPCodecTypeVideo); err != nil {
		panic(err)
	}

	responder, _ := nack.NewResponderInterceptor()
	i.Add(responder)

	generator, err := twcc.NewSenderInterceptor(twcc.SendInterval(1 * time.Millisecond))
	if err != nil {
		panic(err)
	}

	i.Add(generator)

	nackGenerator, _ := nack.NewGeneratorInterceptor()
	i.Add(nackGenerator)

	var candidatesMux sync.Mutex
	pendingCandidates := make([]*webrtc.ICECandidate, 0)
	pendingCandidatesString := make([]string, 0)
	api = webrtc.NewAPI(webrtc.WithSettingEngine(settingEngine), webrtc.WithInterceptorRegistry(i), webrtc.WithMediaEngine(m))
	peerConnection, err = api.NewPeerConnection(webrtc.Configuration{
		PeerIdentity: "test",
		ICEServers: []webrtc.ICEServer{
			{
				URLs: []string{"stun:stun.l.google.com:19302"},
			},
		},
	})

	if err != nil {
		panic(err)
	}

	// defer func() {
	// 	fmt.Printf("Called")
	// 	if cErr := peerConnection.Close(); cErr != nil {
	// 		fmt.Printf("Cannot close peer connection: %v\n", cErr)
	// 	}
	// }()

	wsHandler = NewWSHandler(server_address, "/")
	peerConnection.OnICECandidate(func(c *webrtc.ICECandidate) {
		if c == nil {
			return
		}
		candidatesMux.Lock()
		desc := peerConnection.RemoteDescription()
		if desc == nil {
			pendingCandidates = append(pendingCandidates, c)
		} else {
			payload := []byte(c.ToJSON().Candidate)
			wsHandler.SendMessage(WebsocketPacket{1, 4, string(payload)})
		}
		candidatesMux.Unlock()
	})

	peerConnection.OnConnectionStateChange(func(s webrtc.PeerConnectionState) {
		fmt.Printf("Peer connection state has changed: %s\n", s.String())
		if s == webrtc.PeerConnectionStateFailed {
			fmt.Println("Peer connection has gone to failed exiting")
			os.Exit(0)
		}
		// if s == webrtc.PeerConnectionStateConnected {
		// 	proxyConn.SetWsHandler(wsHandler)
		// }
	})

	peerConnection.OnTrack(func(track *webrtc.TrackRemote, receiver *webrtc.RTPReceiver) {
		println("OnTrack has been called")
		println("MIME type:", track.Codec().MimeType)
		println("Payload type:", track.PayloadType())

		codecName := strings.Split(track.Codec().RTPCodecCapability.MimeType, "/")
		fmt.Printf("Track of type %d has started: %s \n", track.PayloadType(), codecName)

		// Create buffer to receive incoming track data, using 1300 bytes - header bytes
		buf := make([]byte, 1220)

		for {
			_, _, readErr := track.Read(buf)
			if readErr != nil {
				continue
				//panic(err)
			}

			frameBuffer.processPacket(buf[20:])
		}
	})

	var state = Idle
	println("Current state:", state)
	// CLIENT CB
	var handleMessageCallback = func(wsPacket WebsocketPacket) {
		switch wsPacket.MessageType {
		case 1: // hello
			fmt.Println("WebRTCPeer: Received hello")
			offer, err := peerConnection.CreateOffer(nil)
			if err != nil {
				panic(err)
			}
			if err = peerConnection.SetLocalDescription(offer); err != nil {
				panic(err)
			}
			payload, err := json.Marshal(offer)
			if err != nil {
				panic(err)
			}
			wsHandler.SendMessage(WebsocketPacket{1, 2, string(payload)})
			state = Hello
			fmt.Printf("WebRTCPeer: Current state: %d\n", state)
		case 2: // offer
			fmt.Println("WebRTCPeer: Received offer")
			offer := webrtc.SessionDescription{}
			err := json.Unmarshal([]byte(wsPacket.Message), &offer)
			if err != nil {
				panic(err)
			}
			err = peerConnection.SetRemoteDescription(offer)
			if err != nil {
				panic(err)
			}
			answer, err := peerConnection.CreateAnswer(nil)
			if err != nil {
				panic(err)
			}
			if err = peerConnection.SetLocalDescription(answer); err != nil {
				panic(err)
			}
			payload, err := json.Marshal(answer)
			if err != nil {
				panic(err)
			}
			wsHandler.SendMessage(WebsocketPacket{1, 3, string(payload)})
			state = Offer
			fmt.Printf("WebRTCPeer: Current state: %d\n", state)
		case 3: // answer
			fmt.Println("WebRTCPeer: Received answer")
			answer := webrtc.SessionDescription{}
			err := json.Unmarshal([]byte(wsPacket.Message), &answer)
			if err != nil {
				panic(err)
			}
			if err := peerConnection.SetRemoteDescription(answer); err != nil {
				panic(err)
			}
			candidatesMux.Lock()
			for _, c := range pendingCandidates {
				payload := []byte(c.ToJSON().Candidate)
				wsHandler.SendMessage(WebsocketPacket{1, 4, string(payload)})
			}
			for _, c := range pendingCandidatesString {
				if candidateErr := peerConnection.AddICECandidate(webrtc.ICECandidateInit{Candidate: c}); candidateErr != nil {
					panic(candidateErr)
				}
			}
			candidatesMux.Unlock()
			state = Answer
			fmt.Printf("WebRTCPeer: Current state: %d\n", state)
		case 4: // candidate
			fmt.Println("WebRTCPeer: Received candidate")
			candidate := wsPacket.Message
			desc := peerConnection.RemoteDescription()
			if desc == nil {
				pendingCandidatesString = append(pendingCandidatesString, candidate)
			} else {
				if candidateErr := peerConnection.AddICECandidate(webrtc.ICECandidateInit{Candidate: candidate}); candidateErr != nil {
					panic(candidateErr)
				}
			}
		default:
			println(fmt.Sprintf("Received non-compliant message type %d", wsPacket.MessageType))
		}
	}

	wsHandler.StartListening(handleMessageCallback)

	return true
}

//export getNextFrameInfo
func getNextFrameInfo() *C.char {
	f_info := frameBuffer.nextFrameInfo()

	f_json, _ := json.Marshal(f_info)

	return C.CString(string(f_json))
}

//export getNextFrameSize
func getNextFrameSize() C.uint {
	data_size := frameBuffer.nextFrameSize()

	return C.uint(data_size)
}

//export getNextFrameNr
func getNextFrameNr() C.uint {
	frame_nr := frameBuffer.nextFrameNr()

	return C.uint(frame_nr)
}

//export getNextFrameIdx
func getNextFrameIdx() C.uint {
	frame_idx := frameBuffer.nextFrameIdx()

	return C.uint(frame_idx)
}

//export getNextFrame
func getNextFrame(buffer *C.char) C.uint {
	data := frameBuffer.nextFrame()

	cBuf := unsafe.Pointer(buffer)
	goSliceHeader := (*[1 << 30]byte)(cBuf)[:len(data):len(data)]
	bytesCopied := copy(goSliceHeader, data)

	return C.uint(bytesCopied)
}

//export getLastDownloadedFrameNr
func getLastDownloadedFrameNr() C.uint {
	frame_nr := frameBuffer.lastCompleteFrameNr()

	return C.uint(frame_nr)
}

//export sendWSMessage
func sendWSMessage(message_c *C.char, message_type C.int) {
	message := C.GoString(message_c)
	messageType := int(message_type)

	wsHandler.SendMessage(WebsocketPacket{1, uint64(messageType), message})
}

//export clearBuffer
func clearBuffer() {
	frameBuffer.clear()
}

//export clearConnection
func clearConnection() {
	if cErr := peerConnection.Close(); cErr != nil {
		fmt.Printf("Cannot close peer connection: %v\n", cErr)
	}

	if wsHandler != nil && wsHandler.conn != nil {
		wsHandler.conn.Close()
	}

	api = nil
	wsHandler = nil
}

func main() {
	// Not need to build
}
