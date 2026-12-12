import { AddTrackRequest, type TrackInfo } from '@livekit/protocol';
import type PCTransport from './PCTransport';
import type RTCEngine from './RTCEngine';
import type LocalTrack from './track/LocalTrack';
import type LocalTrackPublication from './track/LocalTrackPublication';
import { Track } from './track/Track';
import type { TrackPublishOptions } from './track/options';
/**
 * The CID the server matches an AddTrack request to: the track id in the MSID of the sender whose
 * stream is `streamId`, in the offer `sdp`.
 */
export declare function reservedSenderCid(sdp: string, streamId: string): string | undefined;
/** Copy publication settings while preserving preset accessors used by ordinary publication. */
export declare function snapshotPublishOptions(options: TrackPublishOptions): TrackPublishOptions;
/** The video format to reserve before opening a camera. */
export interface PreparedVideoFormat {
    width: number;
    height: number;
    frameRate?: number;
}
/** Publication intent that can be resolved without requesting device access. @internal */
export type PreparePublicationOptions = {
    source: Track.Source.Microphone;
    /** Otherwise inferred from forceStereo, defaulting to mono. */
    format?: {
        channelCount: 1 | 2;
    };
    publishOptions?: TrackPublishOptions;
} | {
    source: Track.Source.Camera;
    format: PreparedVideoFormat;
    publishOptions?: TrackPublishOptions;
};
/** A room-owned reservation; creating it never requests camera or microphone access. @internal */
export interface PreparedPublication {
    /**
     * Binds captured media once the reservation is registered. Uses ordinary publication when the
     * reservation cannot be negotiated or the captured format differs. Does not take ownership on
     * failure.
     */
    attachTrack(track: LocalTrack): Promise<LocalTrackPublication>;
    /** Cancels an unbound reservation without disconnecting the room or stopping caller-owned media. */
    cancel(): Promise<void>;
}
/** The negotiated sender owned by a preparation until normal publication takes over. */
export interface InitialPublicationSender {
    engine: RTCEngine;
    transport: PCTransport;
    transceiver: RTCRtpTransceiver;
    accepted: Promise<TrackInfo>;
}
/** Internal implementation shared by the room, engine, and ordinary publish pipeline. */
export declare class PreparedPublicationState implements PreparedPublication {
    readonly specification: PreparePublicationOptions;
    readonly options: TrackPublishOptions;
    readonly encodings: RTCRtpEncodingParameters[];
    readonly codec: string;
    /** Whether a sender can be reserved before capture (codec, platform, encryption). */
    readonly canReserve: boolean;
    private publish?;
    private release?;
    readonly request: AddTrackRequest;
    readonly kind: Track.Kind;
    startBitrate?: number;
    private cancelled?;
    private initial?;
    /** Server identity used to scope early subscription notifications to this reservation. */
    initialTrackSid?: string;
    private boundTrack?;
    private attaching?;
    private cancelling?;
    private committed;
    /** Whether the engine reserved a sender or decided that it cannot. */
    private settled;
    private ownsBuffer;
    private resolveRegistered;
    private rejectRegistered;
    private rejectCancelled;
    /** Settles once the engine reserved a sender, or decided that this connection cannot. */
    private registered;
    private readonly cancellation;
    constructor(specification: PreparePublicationOptions, options: TrackPublishOptions, encodings: RTCRtpEncodingParameters[], codec: string, 
    /** Whether a sender can be reserved before capture (codec, platform, encryption). */
    canReserve: boolean, publish?: ((track: LocalTrack, prepared: PreparedPublicationState) => Promise<LocalTrackPublication>) | undefined, release?: ((prepared: PreparedPublicationState) => void) | undefined);
    attachTrack(track: LocalTrack): Promise<LocalTrackPublication>;
    private attach;
    /** Transfer the sender to ordinary publication before emitting application events. */
    commit(): void;
    /** Whether ordinary publication now owns the sender. */
    get isCommitted(): boolean;
    /** Whether this preparation was cancelled before it entered an offer. */
    get isCancelled(): boolean;
    /** Settles once the engine reserved a sender or decided that it cannot. */
    get registration(): Promise<void>;
    /** Whether the engine still has to reserve a sender for this publication. */
    get isWaitingForSender(): boolean;
    /** The connection cannot reserve a sender: attachment publishes as usual. */
    skipReservation(): void;
    /** Fails pending attachment even if capture has not completed yet. */
    disconnected(): void;
    /** Takes ownership of a reserved sender whose AddTrack request is in flight. */
    reserve(initial: InitialPublicationSender): void;
    /** Detaches a discarded connection attempt; attachment will use ordinary publication. */
    fallback(): void;
    private resetRegistration;
    /** Returns a compatible reserved sender, otherwise removes it before ordinary publication. */
    senderFor(track: LocalTrack, engine: RTCEngine): Promise<InitialPublicationSender | undefined>;
    /** Rejects continuations after cancellation or teardown. */
    assertActive(): void;
    cancel(): Promise<void>;
    private removeInitial;
    private finish;
}
//# sourceMappingURL=PreparedPublication.d.ts.map