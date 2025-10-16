package main

/*
#include <stdint.h>
#include <string.h>
*/
import "C"
import (
	"encoding/json"
	"fmt"
	"strings"
	"sync"
	"time"

	"github.com/pion/interceptor"
	"github.com/pion/interceptor/pkg/nack"
	"github.com/pion/interceptor/pkg/report"
	"github.com/pion/interceptor/pkg/stats"
	"github.com/pion/interceptor/pkg/twcc"
	"github.com/pion/rtcp"

	"unsafe"

	"github.com/pion/sdp/v3"
	"github.com/pion/webrtc/v3"
)

const (
	Idle     int = 0
	Hello    int = 1
	Offer    int = 2
	Answer   int = 3
	Ready    int = 4
	Finished int = 5
)

type NetworkStats struct {
	sync.Mutex
	Timestamp         int64
	BytesReceived     uint64
	PacketsLost       int64
	LossRate          float64
	Jitter            float64
	CurrentBitrateBPS float64 // Bits per second
}

var api *webrtc.API
var peerConnection *webrtc.PeerConnection
var wsHandler *WebsocketHandler

// Variables for stat collector
var statsGetter stats.Getter

var net_stats *NetworkStats
var statCollectDone chan struct{}

var frameBuffer *FrameBuffer

var state = Idle

type RTCPLoggerFactory struct{}

func (f *RTCPLoggerFactory) NewInterceptor(id string) (interceptor.Interceptor, error) {
	fmt.Println("RTCPLoggerFactory.NewInterceptor called for:", id)
	return &RTCPLogger{name: id}, nil
}

type RTCPLogger struct {
	interceptor.NoOp
	name string
}

func (l *RTCPLogger) BindRTCPReader(reader interceptor.RTCPReader) interceptor.RTCPReader {
	return interceptor.RTCPReaderFunc(func(b []byte, a interceptor.Attributes) (int, interceptor.Attributes, error) {
		n, attr, err := reader.Read(b, a)
		if n > 0 {
			pkts, parseErr := rtcp.Unmarshal(b[:n])
			if parseErr != nil {
				fmt.Printf("[%s] RTCP unmarshal error: %v\n", l.name, parseErr)
			} else {
				for _, p := range pkts {
					fmt.Printf("[%s] Received RTCP: %T %v\n", l.name, p, p)
				}
			}
		}
		return n, attr, err
	})
}

func (l *RTCPLogger) BindRTCPWriter(writer interceptor.RTCPWriter) interceptor.RTCPWriter {
	return interceptor.RTCPWriterFunc(func(pkts []rtcp.Packet, a interceptor.Attributes) (int, error) {
		for _, pkt := range pkts {
			fmt.Printf("[%s] Sending RTCP: %T %v\n", l.name, pkt, pkt)
		}
		return writer.Write(pkts, a)
	})
}

//export connect
func connect(server_addr_c *C.char) bool {
	fmt.Println("[Client] Initializing WebRTC Module")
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
		//{Type: "transport-cc", Parameter: ""},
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

	// Congestion Controller
	// congestionController, err := cc.NewInterceptor(func() (cc.BandwidthEstimator, error) {
	// 	return gcc.NewSendSideBWE(gcc.SendSideBWEMinBitrate(250000*30*8), gcc.SendSideBWEInitialBitrate(250000*30*8), gcc.SendSideBWEMaxBitrate(500_000_000))
	// })
	// if err != nil {
	// 	panic(err)
	// }
	// i.Add(congestionController)

	// For Stats
	statsInterceptorFactory, err := stats.NewInterceptor()
	if err != nil {
		panic(err)
	}
	statsInterceptorFactory.OnNewPeerConnection(func(id string, g stats.Getter) {
		statsGetter = g
	})
	i.Add(statsInterceptorFactory)

	// RTCPReports
	srInterceptor, err := report.NewSenderInterceptor(report.SenderInterval(10 * time.Millisecond))
	if err != nil {
		panic(err)
	}

	rrInterceptor, err := report.NewReceiverInterceptor(report.ReceiverInterval(10 * time.Millisecond))
	if err != nil {
		panic(err)
	}
	i.Add(srInterceptor)
	i.Add(rrInterceptor)

	// TWCC
	if err := m.RegisterHeaderExtension(webrtc.RTPHeaderExtensionCapability{URI: sdp.TransportCCURI}, webrtc.RTPCodecTypeVideo); err != nil {
		panic(err)
	}
	generator, err := twcc.NewSenderInterceptor(twcc.SendInterval(10 * time.Millisecond))
	if err != nil {
		panic(err)
	}
	twccInt, _ := twcc.NewHeaderExtensionInterceptor()
	i.Add(generator)
	i.Add(twccInt)

	// NACK
	responder, _ := nack.NewResponderInterceptor()
	nackGenerator, _ := nack.NewGeneratorInterceptor()
	i.Add(responder)
	i.Add(nackGenerator)

	// Else
	// i.Add(&RTCPLoggerFactory{})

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

	net_stats = &NetworkStats{}
	statCollectDone = make(chan struct{})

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
		fmt.Printf("[Client] Peer connection state has changed: %s\n", s.String())
		switch s {
		case webrtc.PeerConnectionStateFailed:
			fmt.Println("[Client] Peer connection has gone to failed exiting")
		case webrtc.PeerConnectionStateDisconnected:
			if statCollectDone != nil {
				close(statCollectDone)
			}
			// case webrtc.PeerConnectionStateClosed:
			// 	if statCollectDone != nil {
			// 		close(statCollectDone)
			// 	}
		}
	})

	peerConnection.OnTrack(func(track *webrtc.TrackRemote, receiver *webrtc.RTPReceiver) {
		println("[Client] OnTrack has been called")
		println("[Client] MIME type:", track.Codec().MimeType)
		println("[Client] Payload type:", track.PayloadType())

		codecName := strings.Split(track.Codec().RTPCodecCapability.MimeType, "/")
		fmt.Printf("[Client] Track of type %d has started: %s \n", track.PayloadType(), codecName)

		// Create buffer to receive incoming track data, using 1300 bytes - header bytes
		buf := make([]byte, 1300)

		ssrc := uint32(track.SSRC())
		go runStatsCollector(ssrc)

		go func() {
			for {
				// Read the RTCP packets as they become available for our new remote track
				_, _, rtcpErr := receiver.ReadRTCP()
				if rtcpErr != nil {
					panic(rtcpErr)
				}

				// for _, r := range rtcpPackets {
				// 	// Print a string description of the packets
				// 	if stringer, canString := r.(fmt.Stringer); canString {
				// 		fmt.Printf("Received RTCP Packet: %v", stringer.String())
				// 	}
				// }
			}
		}()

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
	println("[Client] Current state:", state)
	// CLIENT CB
	var handleMessageCallback = func(wsPacket WebsocketPacket) {
		switch wsPacket.MessageType {
		case 1: // hello
			fmt.Println("[Client] WebRTCPeer: Received hello")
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
			fmt.Printf("[Client] WebRTCPeer: Current state: %d\n", state)
		case 2: // offer
			fmt.Println("[Client] WebRTCPeer: Received offer")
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
			fmt.Printf("[Client] WebRTCPeer: Current state: %d\n", state)
		case 3: // answer
			fmt.Println("[Client] WebRTCPeer: Received answer")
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
			fmt.Printf("[Client] WebRTCPeer: Current state: %d\n", state)
		case 4: // candidate
			fmt.Println("[Client] WebRTCPeer: Received candidate")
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
			println(fmt.Sprintf("[Client] Received non-compliant message type %d", wsPacket.MessageType))
		}
	}

	wsHandler.StartListening(handleMessageCallback)

	return true
}

//export getNextFrameInfo
func getNextFrameInfo(buffer *C.char, bufferLen C.int) C.int {
	finfo := frameBuffer.nextFrameInfo()
	jsonData, _ := json.Marshal(finfo)
	if len(jsonData) > int(bufferLen) {
		return -1
	}

	C.memcpy(unsafe.Pointer(buffer), unsafe.Pointer(&jsonData[0]), C.size_t(len(jsonData)))
	return C.int(len(jsonData))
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

//export getNextFrameStartTS
func getNextFrameStartTS() C.int64_t {
	ts := frameBuffer.nextFrameStartTS()

	return C.int64_t(ts)
}

//export getNextFrameEndTS
func getNextFrameEndTS() C.int64_t {
	ts := frameBuffer.nextFrameEndTS()

	return C.int64_t(ts)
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

//export getCurrentBps
func getCurrentBps() C.double {
	net_stats.Lock()
	current_bps := net_stats.CurrentBitrateBPS
	net_stats.Unlock()

	return C.double(current_bps)
}

//export getCurrentLossRate
func getCurrentLossRate() C.double {
	net_stats.Lock()
	loss_rate := net_stats.LossRate
	net_stats.Unlock()

	return C.double(loss_rate)
}

//export sendWSMessage
func sendWSMessage(message_c *C.char, message_type C.int) {
	message := C.GoString(message_c)
	messageType := int(message_type)

	wsHandler.SendMessage(WebsocketPacket{1, uint64(messageType), message})
}

//export getBufferSize
func getBufferSize() C.uint {
	bsize := frameBuffer.getBufferSize()

	return C.uint(bsize)
}

//export clearBuffer
func clearBuffer() {
	frameBuffer.clear()
}

//export clearConnection
func clearConnection() {
	if cErr := peerConnection.Close(); cErr != nil {
		fmt.Printf("[Client] Cannot close peer connection: %v\n", cErr)
	}

	if wsHandler != nil && wsHandler.conn != nil {
		wsHandler.conn.Close()
	}

	api = nil
	wsHandler = nil
}

func runStatsCollector(ssrc uint32) {
	fmt.Println("[Client] WebRTC stats collector started.")
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()

	var previousTimestamp time.Time
	var previousBytesReceived uint64
	var previousPacketsReceived uint64 = 0
	var previousPacketsLost int64 = 0
	var currentBitrateBPS float64 = 0.0

	for {
		select {
		case <-ticker.C:
			stats_all := statsGetter.Get(ssrc)
			if stats_all == nil {
				continue
			}
			ibd_stats := stats_all.InboundRTPStreamStats
			now := time.Now()
			if !previousTimestamp.IsZero() {
				secondsElapsed := now.Sub(previousTimestamp).Seconds()
				bytesDelta := float64(ibd_stats.BytesReceived - previousBytesReceived)

				currentBitrateBPS = (bytesDelta * 8) / secondsElapsed
			}
			previousTimestamp = now
			previousBytesReceived = ibd_stats.BytesReceived

			packets_losts := float64(ibd_stats.PacketsLost - previousPacketsLost)
			packets_received := float64(ibd_stats.PacketsReceived - previousPacketsReceived)
			loss_rate := 100 * packets_losts / (packets_received + packets_losts)

			net_stats.Lock()
			net_stats.Timestamp = now.UnixMilli()
			net_stats.BytesReceived = ibd_stats.BytesReceived
			net_stats.PacketsLost = ibd_stats.PacketsLost
			net_stats.LossRate = loss_rate
			net_stats.Jitter = ibd_stats.Jitter
			net_stats.CurrentBitrateBPS = currentBitrateBPS
			net_stats.Unlock()

			// stats := peerConnection.GetStats()
			// for _, report := range stats {
			// 	if pairStats, ok := report.(webrtc.ICECandidatePairStats); ok {
			// 		if pairStats.Nominated && pairStats.State == webrtc.StatsICECandidatePairStateSucceeded {
			// 			rttInMs := pairStats.CurrentRoundTripTime * 1000
			// 			fmt.Printf("[ICE] RTT: %v ms", rttInMs)
			// 		}
			// 	}
			// }

			// rtt := stats_all.RemoteInboundRTPStreamStats.RoundTripTime
			// fmt.Printf(" [RTCP-In] RTT: %v ms", rtt.Milliseconds())

			// rtt2 := stats_all.RemoteOutboundRTPStreamStats.RoundTripTime
			// fmt.Printf(" [RTCP-Out] RTT: %v ms\n", rtt2.Milliseconds())
		case <-statCollectDone:
			fmt.Println("[Client] WebRTC stats collector stopping.")
			return
		}
	}
}

func main() {
	// Not need to build
}
