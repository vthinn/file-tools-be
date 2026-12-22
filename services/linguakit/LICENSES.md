# Danh mục giấy phép cho bản thử local

Mô hình và runtime dùng giấy phép cho phép sử dụng thương mại theo điều kiện của từng bản. Khi phân phối, kèm văn bản giấy phép, thông báo bản quyền và các thông báo áp dụng cho đúng phiên bản thực tế. Node.js và hệ thống trong ảnh nền có manifest và giấy phép riêng.

| Thành phần | Phiên bản và nguồn | Giấy phép |
|---|---|---|
| Trọng số dịch | [Qwen3-4B-Q4_K_M.gguf](https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf), revision `bc640142c66e1fdd12af0bd68f40445458f3869b` | [Apache 2.0 của bộ trọng số](https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/bc640142c66e1fdd12af0bd68f40445458f3869b/LICENSE) |
| Runtime | [llama.cpp và ggml](https://github.com/ggml-org/llama.cpp) | [MIT](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) |

SHA-256 công bố cho tệp GGUF là `7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5`. Dịch vụ Node sử dụng các module chuẩn, không cài thêm npm dependency.
