// video and music with apple's own tools, since ffmpeg can't run on an iphone

#import "Media.h"
#import <AVFoundation/AVFoundation.h>
#import <UIKit/UIKit.h>

@interface Job : NSObject
@property (atomic) double at;  // 0 to 1 while it works, 2 done, -1 failed
@property (atomic) BOOL cancelled;
@property (atomic, copy) NSString *said;
@property (atomic, strong) AVAssetExportSession *session;
@property (atomic, strong) AVAssetWriter *writer;
@end

@implementation Job
- (void)fail:(NSString *)why {
    self.said = why ?: @"it didn't work";
    self.at = -1;
}
@end

static NSMutableDictionary<NSNumber *, Job *> *jobs;
static int lastJob;

static NSURL *fileURL(NSString *path) {
    return [NSURL fileURLWithPath:path];
}

static AVURLAsset *openAsset(NSString *path) {
    return [AVURLAsset URLAssetWithURL:fileURL(path) options:@{AVURLAssetPreferPreciseDurationAndTimingKey: @YES}];
}

static AVAssetTrack *firstTrack(AVAsset *asset, AVMediaType type) {
    return [asset tracksWithMediaType:type].firstObject;
}

static NSString *codecOf(AVAssetTrack *track) {
    if (!track.formatDescriptions.count) return nil;
    FourCharCode c = CMFormatDescriptionGetMediaSubType((__bridge CMFormatDescriptionRef)track.formatDescriptions.firstObject);
    char text[5] = {(char)(c >> 24), (char)(c >> 16), (char)(c >> 8), (char)c, 0};
    for (int i = 0; i < 4; i++) if (text[i] < 32 || text[i] > 126) text[i] = '?';
    return [NSString stringWithUTF8String:text];
}

static double seconds(CMTime time) {
    double s = CMTimeGetSeconds(time);
    return isfinite(s) && s > 0 ? s : 0;
}

static BOOL sideways(AVAssetTrack *track) {
    CGAffineTransform t = track.preferredTransform;
    return fabs(t.b) > fabs(t.a);
}

int GrabProbe(const char *path, char *out, int size) {
    @autoreleasepool {
        @try {
            AVURLAsset *asset = openAsset(@(path));
            AVAssetTrack *video = firstTrack(asset, AVMediaTypeVideo), *audio = firstTrack(asset, AVMediaTypeAudio);
            if (!video && !audio) return 0;
            NSMutableDictionary *about = [NSMutableDictionary dictionary];
            about[@"duration"] = @(seconds(asset.duration));
            if (video) {
                CGSize s = video.naturalSize;
                BOOL turned = sideways(video);
                about[@"video"] = codecOf(video) ?: @"?";
                about[@"width"] = @((int)round(turned ? s.height : s.width));
                about[@"height"] = @((int)round(turned ? s.width : s.height));
                about[@"fps"] = @(isfinite(video.nominalFrameRate) ? video.nominalFrameRate : 0);
            }
            if (audio) about[@"audio"] = codecOf(audio) ?: @"?";
            NSData *json = [NSJSONSerialization dataWithJSONObject:about options:0 error:nil];
            if (!json || (int)json.length >= size) return 0;
            memcpy(out, json.bytes, json.length);
            out[json.length] = 0;
            return 1;
        } @catch (NSException *e) {
            return 0;
        }
    }
}

int GrabFrame(const char *path, double at, const char *out) {
    @autoreleasepool {
        @try {
            AVAssetImageGenerator *maker = [[AVAssetImageGenerator alloc] initWithAsset:openAsset(@(path))];
            maker.appliesPreferredTrackTransform = YES;
            maker.maximumSize = CGSizeMake(640, 640);
            CGImageRef image = [maker copyCGImageAtTime:CMTimeMakeWithSeconds(at, 600) actualTime:NULL error:nil];
            if (!image) return 0;
            NSData *jpeg = UIImageJPEGRepresentation([UIImage imageWithCGImage:image], 0.85);
            CGImageRelease(image);
            return [jpeg writeToFile:@(out) atomically:YES] ? 1 : 0;
        } @catch (NSException *e) {
            return 0;
        }
    }
}

// --- putting a downloaded video and its sound into one file, nothing gets re-encoded

static void merge(NSDictionary *todo, Job *job) {
    AVMutableComposition *mix = [AVMutableComposition composition];
    NSArray *parts = @[@[@"video", AVMediaTypeVideo], @[@"audio", AVMediaTypeAudio]];
    for (NSArray *part in parts) {
        NSString *path = todo[part[0]];
        if (![path isKindOfClass:NSString.class]) continue;
        AVURLAsset *asset = openAsset(path);
        AVAssetTrack *from = firstTrack(asset, part[1]);
        if (!from) return [job fail:[NSString stringWithFormat:@"no %@ in the file", part[0]]];
        AVMutableCompositionTrack *to = [mix addMutableTrackWithMediaType:part[1] preferredTrackID:kCMPersistentTrackID_Invalid];
        NSError *error = nil;
        if (![to insertTimeRange:from.timeRange ofTrack:from atTime:kCMTimeZero error:&error]) return [job fail:error.localizedDescription];
        if ([part[1] isEqual:AVMediaTypeVideo]) to.preferredTransform = from.preferredTransform;
    }
    AVAssetExportSession *session = [[AVAssetExportSession alloc] initWithAsset:mix presetName:AVAssetExportPresetPassthrough];
    if (!session) return [job fail:@"iOS can't export this"];
    session.outputURL = fileURL(todo[@"out"]);
    session.outputFileType = [todo[@"video"] isKindOfClass:NSString.class] ? AVFileTypeMPEG4 : AVFileTypeAppleM4A;
    session.shouldOptimizeForNetworkUse = YES;
    job.session = session;
    [session exportAsynchronouslyWithCompletionHandler:^{
        if (session.status == AVAssetExportSessionStatusCompleted) job.at = 2;
        else [job fail:session.error.localizedDescription];
    }];
}

// --- converting and compressing

static AVFileType fileType(NSString *ext) {
    return @{@"mp4": AVFileTypeMPEG4, @"mov": AVFileTypeQuickTimeMovie, @"m4v": AVFileTypeAppleM4V, @"m4a": AVFileTypeAppleM4A,
             @"wav": AVFileTypeWAVE, @"aiff": AVFileTypeAIFF, @"caf": AVFileTypeCoreAudioFormat}[ext];
}

static void pump(AVAssetReaderOutput *from, AVAssetWriterInput *to, dispatch_group_t group, Job *job, double length) {
    __block BOOL finished = NO;
    dispatch_group_enter(group);
    [to requestMediaDataWhenReadyOnQueue:dispatch_queue_create("grab.pump", DISPATCH_QUEUE_SERIAL) usingBlock:^{
        while (!finished && to.isReadyForMoreMediaData) {
            BOOL ok = NO;
            CMSampleBufferRef part = job.cancelled ? NULL : [from copyNextSampleBuffer];
            if (part) {
                if (length > 0) job.at = MIN(MAX(seconds(CMSampleBufferGetPresentationTimeStamp(part)) / length, 0), 0.99);
                ok = [to appendSampleBuffer:part];
                CFRelease(part);
            }
            if (!ok) {
                finished = YES;
                [to markAsFinished];
                dispatch_group_leave(group);
            }
        }
    }];
}

static void encode(NSDictionary *todo, Job *job) {
    NSError *error = nil;
    AVURLAsset *asset = openAsset(todo[@"src"]);
    NSDictionary *video = [todo[@"video"] isKindOfClass:NSDictionary.class] ? todo[@"video"] : nil;
    NSDictionary *audio = [todo[@"audio"] isKindOfClass:NSDictionary.class] ? todo[@"audio"] : nil;
    AVFileType type = fileType(todo[@"type"]);
    double length = seconds(asset.duration);
    if (!type) return [job fail:@"iPhones can't make this type"];

    AVAssetReader *reader = [AVAssetReader assetReaderWithAsset:asset error:&error];
    if (!reader) return [job fail:error.localizedDescription];
    AVAssetWriter *writer = [AVAssetWriter assetWriterWithURL:fileURL(todo[@"out"]) fileType:type error:&error];
    if (!writer) return [job fail:error.localizedDescription];
    writer.shouldOptimizeForNetworkUse = YES;
    job.writer = writer;
    AVAssetReaderOutput *videoOut = nil, *audioOut = nil;
    AVAssetWriterInput *videoIn = nil, *audioIn = nil;

    AVAssetTrack *picture = video ? firstTrack(asset, AVMediaTypeVideo) : nil;
    if (picture) {
        int width = [video[@"width"] intValue] / 2 * 2, height = [video[@"height"] intValue] / 2 * 2;
        if (sideways(picture)) {
            int w = width;
            width = height;
            height = w;
        }
        BOOL hevc = [video[@"codec"] isEqual:@"hvc1"];
        double fps = [video[@"fps"] doubleValue] ?: 30, had = picture.nominalFrameRate;
        NSMutableDictionary *how = [@{AVVideoAverageBitRateKey: @([video[@"kbps"] intValue] * 1000),
                                      AVVideoMaxKeyFrameIntervalDurationKey: @5} mutableCopy];
        if (!hevc) how[AVVideoProfileLevelKey] = AVVideoProfileLevelH264HighAutoLevel;
        NSDictionary *pixels = @{(id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange)};
        if (had > 0 && fps < had * 0.9) {  // fewer pictures a second
            AVMutableVideoComposition *slower = [AVMutableVideoComposition videoCompositionWithPropertiesOfAsset:asset];
            slower.frameDuration = CMTimeMakeWithSeconds(1 / fps, 60000);
            AVAssetReaderVideoCompositionOutput *out = [AVAssetReaderVideoCompositionOutput
                assetReaderVideoCompositionOutputWithVideoTracks:@[picture] videoSettings:pixels];
            out.videoComposition = slower;
            videoOut = out;
            if (sideways(picture)) {  // this way it already comes out upright
                int w = width;
                width = height;
                height = w;
            }
        } else {
            videoOut = [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:picture outputSettings:pixels];
        }
        videoOut.alwaysCopiesSampleData = NO;
        videoIn = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeVideo outputSettings:@{
            AVVideoCodecKey: hevc ? AVVideoCodecTypeHEVC : AVVideoCodecTypeH264,
            AVVideoWidthKey: @(width), AVVideoHeightKey: @(height),
            AVVideoScalingModeKey: AVVideoScalingModeResize,
            AVVideoCompressionPropertiesKey: how}];
        if ([videoOut isKindOfClass:AVAssetReaderTrackOutput.class]) videoIn.transform = picture.preferredTransform;
        videoIn.expectsMediaDataInRealTime = NO;
    }

    AVAssetTrack *sound = audio ? firstTrack(asset, AVMediaTypeAudio) : nil;
    if (sound) {
        BOOL plain = [@[@"wav", @"aiff", @"caf"] containsObject:todo[@"type"]];
        int kbps = [audio[@"kbps"] intValue], channels = plain || kbps >= 64 ? 2 : 1;
        NSMutableDictionary *raw = [@{AVFormatIDKey: @(kAudioFormatLinearPCM), AVSampleRateKey: @44100, AVNumberOfChannelsKey: @(channels),
                                      AVLinearPCMBitDepthKey: @16, AVLinearPCMIsFloatKey: @NO, AVLinearPCMIsBigEndianKey: @NO,
                                      AVLinearPCMIsNonInterleaved: @NO} mutableCopy];
        audioOut = [AVAssetReaderAudioMixOutput assetReaderAudioMixOutputWithAudioTracks:@[sound] audioSettings:[raw copy]];
        audioOut.alwaysCopiesSampleData = NO;
        NSDictionary *settings;
        if (plain) {
            raw[AVLinearPCMIsBigEndianKey] = @([todo[@"type"] isEqual:@"aiff"]);
            settings = raw;
        } else {
            int most = channels == 2 ? 320 : 160, least = channels == 2 ? 64 : 32;
            settings = @{AVFormatIDKey: @(kAudioFormatMPEG4AAC), AVSampleRateKey: @44100, AVNumberOfChannelsKey: @(channels),
                         AVEncoderBitRateKey: @(MIN(MAX(kbps, least), most) * 1000)};
        }
        audioIn = [AVAssetWriterInput assetWriterInputWithMediaType:AVMediaTypeAudio outputSettings:settings];
        audioIn.expectsMediaDataInRealTime = NO;
    }
    if (!videoIn && !audioIn) return [job fail:@"nothing in there to use"];

    for (NSArray *pair in @[@[(id)videoOut ?: NSNull.null, (id)videoIn ?: NSNull.null], @[(id)audioOut ?: NSNull.null, (id)audioIn ?: NSNull.null]]) {
        if (pair[0] == NSNull.null) continue;
        if (![reader canAddOutput:pair[0]] || ![writer canAddInput:pair[1]]) return [job fail:@"iOS can't work with this file"];
        [reader addOutput:pair[0]];
        [writer addInput:pair[1]];
    }
    if (![reader startReading]) return [job fail:reader.error.localizedDescription];
    if (![writer startWriting]) return [job fail:writer.error.localizedDescription];
    [writer startSessionAtSourceTime:kCMTimeZero];

    dispatch_group_t group = dispatch_group_create();
    if (videoIn) pump(videoOut, videoIn, group, job, length);
    if (audioIn) pump(audioOut, audioIn, group, job, videoIn ? 0 : length);
    dispatch_group_notify(group, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        if (job.cancelled) {
            [reader cancelReading];
            [writer cancelWriting];
            return [job fail:@"cancelled"];
        }
        if (reader.status == AVAssetReaderStatusFailed) {
            [writer cancelWriting];
            return [job fail:reader.error.localizedDescription];
        }
        if (writer.status == AVAssetWriterStatusFailed) return [job fail:writer.error.localizedDescription];
        [writer finishWritingWithCompletionHandler:^{
            if (writer.status == AVAssetWriterStatusCompleted) job.at = 2;
            else [job fail:writer.error.localizedDescription];
        }];
    });
}

int GrabStart(const char *text) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{ jobs = [NSMutableDictionary dictionary]; });
    @autoreleasepool {
        Job *job = [Job new];
        int number;
        @synchronized (jobs) {
            number = ++lastJob;
            jobs[@(number)] = job;
        }
        @try {
            NSData *json = [NSData dataWithBytes:text length:strlen(text)];
            NSDictionary *todo = [NSJSONSerialization JSONObjectWithData:json options:0 error:nil];
            if ([todo[@"do"] isEqual:@"merge"]) merge(todo, job);
            else encode(todo, job);
        } @catch (NSException *e) {  // apple throws these for settings it doesn't like
            [job fail:e.reason];
        }
        return number;
    }
}

double GrabPoll(int number, char *said, int size) {
    @autoreleasepool {
        Job *job;
        @synchronized (jobs) {
            job = jobs[@(number)];
            // when it breaks halfway, the other half waits forever
            if (job.at >= 0 && job.at < 2 && job.writer.status == AVAssetWriterStatusFailed) [job fail:job.writer.error.localizedDescription];
            if (job.at < 0 || job.at >= 2) [jobs removeObjectForKey:@(number)];
        }
        if (!job) return -1;
        if (job.at < 0) strlcpy(said, job.said.UTF8String ?: "", size);
        else if (job.session && job.at < 2) return MIN(job.session.progress, 0.99);
        return job.at;
    }
}

void GrabCancel(int number) {
    @autoreleasepool {
        @synchronized (jobs) {
            Job *job = jobs[@(number)];
            job.cancelled = YES;
            [job.session cancelExport];
            [jobs removeObjectForKey:@(number)];
        }
    }
}
