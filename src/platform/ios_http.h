#pragma once
#include <string>
#include <vector>

namespace hl {

struct IosHttpResponse {
  int statusCode = 0;
  std::string body;
};

IosHttpResponse iosHttpRequest(const std::string& method,
                               const std::string& url,
                               const std::vector<std::string>& headers,
                               const std::string& bodyData,
                               double timeoutSeconds = 20.0);

void iosOpenUrl(const std::string& url);

}  // namespace hl
