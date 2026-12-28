// the window is the same web page android uses, python runs behind it

#import <QuickLook/QuickLook.h>
#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#include <Python/Python.h>
#import "Media.h"

static NSString *address;  // of the page
static BOOL testing;

// --- python

static NSString *pythonError(void) {
    if (!PyErr_Occurred()) return @"unknown error";
    PyObject *error = PyErr_GetRaisedException(), *text = PyObject_Str(error);
    const char *utf8 = text ? PyUnicode_AsUTF8(text) : NULL;
    NSString *said = [NSString stringWithFormat:@"%s: %s", Py_TYPE(error)->tp_name, utf8 ?: "?"];
    PyErr_SetRaisedException(error);
    PyErr_Print();
    Py_XDECREF(text);
    return said;
}

static BOOL addPath(PyConfig *config, NSString *path) {
    wchar_t *wide = Py_DecodeLocale(path.UTF8String, NULL);
    PyStatus status = PyWideStringList_Append(&config->module_search_paths, wide);
    PyMem_RawFree(wide);
    return !PyStatus_Exception(status);
}

static NSString *startPython(NSString **problem) {
    NSString *base = NSBundle.mainBundle.resourcePath, *home = [base stringByAppendingPathComponent:@"python"];
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    pre.configure_locale = 1;
    PyStatus status = Py_PreInitialize(&pre);
    if (PyStatus_Exception(status)) {
        *problem = @(status.err_msg ?: "python didn't start");
        return nil;
    }
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.buffered_stdio = 0;
    config.write_bytecode = 0;  // the app folder is read only
    config.install_signal_handlers = 0;
    config.module_search_paths_set = 1;
    wchar_t *wide = Py_DecodeLocale(home.UTF8String, NULL);
    PyConfig_SetString(&config, &config.home, wide);
    PyMem_RawFree(wide);
    status = PyConfig_Read(&config);
    NSString *lib = [home stringByAppendingPathComponent:@"lib/python3.13"];
    BOOL ok = !PyStatus_Exception(status) && addPath(&config, lib) && addPath(&config, [lib stringByAppendingPathComponent:@"lib-dynload"])
        && addPath(&config, [base stringByAppendingPathComponent:@"app"]) && addPath(&config, [base stringByAppendingPathComponent:@"app_packages"]);
    if (ok) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (!ok || PyStatus_Exception(status)) {
        *problem = @(status.err_msg ?: "python didn't start");
        return nil;
    }

    NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    NSString *library = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    library = [library stringByAppendingPathComponent:@"Grab"];
    NSString *url = nil;
    PyObject *apple = PyImport_ImportModule("apple");
    PyObject *got = apple ? PyObject_CallMethod(apple, "begin", "ssKKKKK", library.UTF8String, documents.UTF8String,
        (unsigned long long)(uintptr_t)GrabProbe, (unsigned long long)(uintptr_t)GrabFrame, (unsigned long long)(uintptr_t)GrabStart,
        (unsigned long long)(uintptr_t)GrabPoll, (unsigned long long)(uintptr_t)GrabCancel) : NULL;
    if (got && PyUnicode_Check(got)) url = @(PyUnicode_AsUTF8(got));
    else *problem = pythonError();
    Py_XDECREF(got);
    Py_XDECREF(apple);
    PyEval_SaveThread();  // lets python's own threads go on
    return url;
}

static void runPython(NSString *code) {
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        PyGILState_STATE state = PyGILState_Ensure();
        PyRun_SimpleString(code.UTF8String);
        PyGILState_Release(state);
    });
}

// --- the window

@interface Page : UIViewController <WKNavigationDelegate, WKScriptMessageHandlerWithReply, QLPreviewControllerDataSource>
@property (nonatomic, strong) WKWebView *web;
@property (nonatomic, strong) NSURL *showing;
@property (nonatomic, copy) NSString *link;  // came in from outside, waits until the page is there
@property (nonatomic) BOOL ready;
@property (nonatomic) UIBackgroundTaskIdentifier extra;
@end

@implementation Page

- (void)viewDidLoad {
    [super viewDidLoad];
    self.extra = UIBackgroundTaskInvalid;
    self.view.backgroundColor = [UIColor colorNamed:@"back"];
    WKWebViewConfiguration *config = [WKWebViewConfiguration new];
    [config.userContentController addScriptMessageHandlerWithReply:self contentWorld:WKContentWorld.pageWorld name:@"grab"];
    self.web = [[WKWebView alloc] initWithFrame:self.view.bounds configuration:config];
    self.web.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    self.web.navigationDelegate = self;
    self.web.opaque = NO;
    self.web.backgroundColor = self.view.backgroundColor;
    self.web.scrollView.backgroundColor = self.view.backgroundColor;
    self.web.scrollView.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;  // the page does that itself
    [self.view addSubview:self.web];

    NSThread *thread = [[NSThread alloc] initWithBlock:^{
        NSString *problem = nil, *url = startPython(&problem);
        dispatch_async(dispatch_get_main_queue(), ^{
            address = url;
            if (url) [self.web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:url]]];
            else [self failed:problem];
        });
        if (url && testing) runPython(@"import check, threading; threading.Thread(target=check.run_phone).start()");
    }];
    thread.stackSize = 16 << 20;
    [thread start];
}

- (UIStatusBarStyle)preferredStatusBarStyle {
    return UIStatusBarStyleLightContent;
}

- (void)failed:(NSString *)why {
    UITextView *text = [[UITextView alloc] initWithFrame:CGRectInset(self.view.bounds, 20, 80)];
    text.editable = NO;
    text.backgroundColor = UIColor.clearColor;
    text.textColor = UIColor.whiteColor;
    text.font = [UIFont systemFontOfSize:15];
    text.text = [@"Grab couldn't start:\n\n" stringByAppendingString:why ?: @"?"];
    [self.view addSubview:text];
}

- (void)open:(NSString *)link {
    self.link = link;
    if (!self.ready || !link) return;
    NSData *json = [NSJSONSerialization dataWithJSONObject:@[link] options:0 error:nil];
    NSString *list = [[NSString alloc] initWithData:json encoding:NSUTF8StringEncoding];
    [self.web evaluateJavaScript:[NSString stringWithFormat:@"openLink(%@[0])", list] completionHandler:nil];
    self.link = nil;
}

- (void)webView:(WKWebView *)web decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    BOOL own = address && [action.request.URL.absoluteString hasPrefix:address];  // only Grab's own page
    decide(own ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)web {
    self.ready = NO;
    [web reload];
}

- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message
                 replyHandler:(void (^)(id _Nullable, NSString *_Nullable))reply {
    NSArray *body = message.body;
    if (!message.frameInfo.isMainFrame || ![body isKindOfClass:NSArray.class] || body.count != 2) return reply(nil, @"no");
    NSString *what = body[0], *arg = [body[1] description];
    id answer = @"";
    if ([what isEqual:@"ready"]) {
        self.ready = YES;
        [self open:self.link];
    } else if ([what isEqual:@"paste"]) {
        answer = UIPasteboard.generalPasteboard.string ?: UIPasteboard.generalPasteboard.URL.absoluteString ?: @"";
    } else if ([what isEqual:@"open"]) {
        self.showing = [NSURL fileURLWithPath:arg];
        QLPreviewController *preview = [QLPreviewController new];
        preview.dataSource = self;
        [self presentViewController:preview animated:YES completion:nil];
    } else if ([what isEqual:@"share"]) {
        [self share:arg];
    } else if ([what isEqual:@"busy"]) {
        [self busy:arg.intValue > 0];
    }
    reply(answer, nil);
}

- (void)share:(NSString *)list {
    NSArray *paths = [NSJSONSerialization JSONObjectWithData:[list dataUsingEncoding:NSUTF8StringEncoding] options:0 error:nil];
    NSMutableArray<NSURL *> *files = [NSMutableArray array];
    if ([paths isKindOfClass:NSArray.class]) for (NSString *path in paths) [files addObject:[NSURL fileURLWithPath:path]];
    if (!files.count) return;
    UIActivityViewController *sheet = [[UIActivityViewController alloc] initWithActivityItems:files applicationActivities:nil];
    sheet.popoverPresentationController.sourceView = self.view;
    sheet.popoverPresentationController.sourceRect = CGRectMake(CGRectGetMidX(self.view.bounds), CGRectGetMaxY(self.view.bounds) - 80, 1, 1);
    [self presentViewController:sheet animated:YES completion:nil];
}

- (void)busy:(BOOL)busy {
    UIApplication *app = UIApplication.sharedApplication;
    app.idleTimerDisabled = busy;  // the screen stays on, iOS stops apps when it goes off
    if (busy && self.extra == UIBackgroundTaskInvalid) {
        self.extra = [app beginBackgroundTaskWithExpirationHandler:^{ [self endExtra]; }];
    } else if (!busy) {
        [self endExtra];
    }
}

- (void)endExtra {
    if (self.extra == UIBackgroundTaskInvalid) return;
    [UIApplication.sharedApplication endBackgroundTask:self.extra];
    self.extra = UIBackgroundTaskInvalid;
}

- (NSInteger)numberOfPreviewItemsInPreviewController:(QLPreviewController *)controller {
    return self.showing ? 1 : 0;
}

- (id<QLPreviewItem>)previewController:(QLPreviewController *)controller previewItemAtIndex:(NSInteger)index {
    return self.showing;
}

@end

@interface Scene : UIResponder <UIWindowSceneDelegate>
@property (nonatomic, strong) UIWindow *window;
@property (nonatomic, strong) Page *page;
@end

@implementation Scene

- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    if (![scene isKindOfClass:UIWindowScene.class]) return;
    self.page = [Page new];
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController = self.page;
    [self.window makeKeyAndVisible];
    [self scene:scene openURLContexts:options.URLContexts];
}

// grab://https://youtu.be/... opens that link, for shortcuts
- (void)scene:(UIScene *)scene openURLContexts:(NSSet<UIOpenURLContext *> *)contexts {
    NSString *url = contexts.anyObject.URL.absoluteString;
    if (![url hasPrefix:@"grab://"]) return;
    NSString *link = [[url substringFromIndex:7] stringByRemovingPercentEncoding];
    for (NSString *start in @[@"https", @"http"]) {  // iOS eats the second :
        NSString *broken = [start stringByAppendingString:@"//"];
        if ([link hasPrefix:broken]) link = [NSString stringWithFormat:@"%@://%@", start, [link substringFromIndex:broken.length]];
    }
    [self.page open:link];
}

- (void)sceneWillEnterForeground:(UIScene *)scene {
    if (address) runPython(@"import phone; phone.restart()");  // iOS closes the connection while the app sleeps
}

@end

@interface App : UIResponder <UIApplicationDelegate>
@end

@implementation App
- (BOOL)application:(UIApplication *)app didFinishLaunchingWithOptions:(NSDictionary *)options {
    return YES;
}
@end

int main(int argc, char *argv[]) {
    @autoreleasepool {
        for (int i = 1; i < argc; i++) testing |= strcmp(argv[i], "--test") == 0;
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(App.class));
    }
}
