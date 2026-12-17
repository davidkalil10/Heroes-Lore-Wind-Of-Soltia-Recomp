#include "ios_http.h"

#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#import <objc/runtime.h>

static UIWindowScene* g_hlWindowScene = nil;

static void hlAttachWindowToScene(UIWindow* win) {
  if (!win) return;
  UIWindowScene* scene = g_hlWindowScene;
  if (!scene) {
    for (UIScene* s in [UIApplication sharedApplication].connectedScenes) {
      if ([s isKindOfClass:[UIWindowScene class]]) {
        scene = (UIWindowScene*)s;
        break;
      }
    }
  }
  if (scene && win.windowScene != scene) {
    win.windowScene = scene;
    win.frame = scene.coordinateSpace.bounds;
  }
}

@interface UIWindow (HLSceneAttach)
@end

@implementation UIWindow (HLSceneAttach)
+ (void)load {
  static dispatch_once_t onceToken;
  dispatch_once(&onceToken, ^{
    Method orig = class_getInstanceMethod(self, @selector(makeKeyAndVisible));
    Method swiz = class_getInstanceMethod(self, @selector(hl_makeKeyAndVisible));
    if (orig && swiz) {
      method_exchangeImplementations(orig, swiz);
    }
  });
}

- (void)hl_makeKeyAndVisible {
  hlAttachWindowToScene(self);
  [self hl_makeKeyAndVisible];
}
@end

@interface HLSceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (strong, nonatomic) UIWindow* window;
@end

@implementation HLSceneDelegate
- (void)scene:(UIScene*)scene
    willConnectToSession:(UISceneSession*)session
                 options:(UISceneConnectionOptions*)connectionOptions {
  if ([scene isKindOfClass:[UIWindowScene class]]) {
    g_hlWindowScene = (UIWindowScene*)scene;
    for (UIWindow* w in [UIApplication sharedApplication].windows) {
      hlAttachWindowToScene(w);
    }
  }
}
@end

namespace hl {

IosHttpResponse iosHttpRequest(const std::string& method,
                               const std::string& url,
                               const std::vector<std::string>& headers,
                               const std::string& bodyData,
                               double timeoutSeconds) {
  IosHttpResponse out;
  @autoreleasepool {
    NSString* nsUrlStr = [NSString stringWithUTF8String:url.c_str()];
    NSURL* nsUrl = [NSURL URLWithString:nsUrlStr];
    if (!nsUrl) return out;

    NSMutableURLRequest* req = [NSMutableURLRequest requestWithURL:nsUrl
                                                       cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                                   timeoutInterval:timeoutSeconds];
    req.HTTPMethod = [NSString stringWithUTF8String:method.c_str()];
    [req setValue:@"Heroes-Lore-iOS/1.0" forHTTPHeaderField:@"User-Agent"];

    for (const auto& h : headers) {
      size_t colon = h.find(':');
      if (colon == std::string::npos) continue;
      std::string k = h.substr(0, colon);
      std::string v = h.substr(colon + 1);
      while (!v.empty() && (v.front() == ' ' || v.front() == '\t')) v.erase(v.begin());
      NSString* nsK = [NSString stringWithUTF8String:k.c_str()];
      NSString* nsV = [NSString stringWithUTF8String:v.c_str()];
      if (nsK && nsV) {
        [req setValue:nsV forHTTPHeaderField:nsK];
      }
    }

    if (!bodyData.empty()) {
      req.HTTPBody = [NSData dataWithBytes:bodyData.data() length:bodyData.size()];
    }

    dispatch_semaphore_t sem = dispatch_semaphore_create(0);
    __block int statusCode = 0;
    __block std::string respBody;

    NSURLSessionDataTask* task =
        [[NSURLSession sharedSession] dataTaskWithRequest:req
                                        completionHandler:^(NSData* data, NSURLResponse* response, NSError* error) {
                                          if (!error && [response isKindOfClass:[NSHTTPURLResponse class]]) {
                                            statusCode = (int)[(NSHTTPURLResponse*)response statusCode];
                                            if (data && data.length > 0) {
                                              respBody.assign(static_cast<const char*>(data.bytes), data.length);
                                            }
                                          }
                                          dispatch_semaphore_signal(sem);
                                        }];
    [task resume];
    dispatch_semaphore_wait(sem, dispatch_time(DISPATCH_TIME_NOW, (int64_t)((timeoutSeconds + 5.0) * NSEC_PER_SEC)));

    out.statusCode = statusCode;
    out.body = std::move(respBody);
  }
  return out;
}

void iosOpenUrl(const std::string& url) {
  @autoreleasepool {
    NSString* nsUrlStr = [NSString stringWithUTF8String:url.c_str()];
    NSURL* nsUrl = [NSURL URLWithString:nsUrlStr];
    if (!nsUrl) return;
    dispatch_async(dispatch_get_main_queue(), ^{
      [[UIApplication sharedApplication] openURL:nsUrl options:@{} completionHandler:nil];
    });
  }
}

}  // namespace hl
