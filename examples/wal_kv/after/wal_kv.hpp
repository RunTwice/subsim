#pragma once

#include <cstdint>
#include <cstring>
#include <map>
#include <optional>
#include <string>
#include <vector>

#include "subsim/disk.hpp"

namespace demo {

inline uint32_t crc32_bytes(const uint8_t* data, size_t len) {
  uint32_t crc = 0xffffffffU;
  for (size_t i = 0; i < len; ++i) {
    crc ^= data[i];
    for (int b = 0; b < 8; ++b) {
      crc = (crc >> 1) ^ (0xedb88320U & (-(crc & 1U)));
    }
  }
  return ~crc;
}

/// Minimal WAL-backed KV store (AFTER fix):
/// Validates CRC32 before applying each WAL record and truncates torn tail records.
class WalKvStore {
 public:
  static constexpr uint32_t kMagic = 0x57414c31U;  // "WAL1"
  static constexpr size_t kHeaderSize = 16;

  WalKvStore(subsim::SimDisk& disk, std::string path)
      : disk_(disk), path_(std::move(path)) {}

  bool open_and_recover() {
    map_.clear();
    fd_ = disk_.open(path_, true, false);
    if (fd_ < 0) return false;

    int64_t fsz = disk_.file_size(path_);
    if (fsz < 0) return false;
    std::vector<uint8_t> buf(static_cast<size_t>(fsz));
    if (fsz > 0) {
      int64_t n = disk_.pread(fd_, buf.data(), buf.size(), 0);
      if (n < 0) return false;
      buf.resize(static_cast<size_t>(n));
    }

    size_t pos = 0;
    while (pos + kHeaderSize <= buf.size()) {
      uint32_t magic = 0, klen = 0, vlen = 0, stored_crc = 0;
      std::memcpy(&magic, buf.data() + pos, 4);
      std::memcpy(&klen, buf.data() + pos + 4, 4);
      std::memcpy(&vlen, buf.data() + pos + 8, 4);
      std::memcpy(&stored_crc, buf.data() + pos + 12, 4);
      if (magic != kMagic) break;
      if (klen > 1024 || vlen > 4096) break;
      if (pos + kHeaderSize + klen + vlen > buf.size()) break;

      std::vector<uint8_t> crc_input(8 + klen + vlen);
      std::memcpy(crc_input.data(), buf.data() + pos + 4, 8);
      std::memcpy(crc_input.data() + 8, buf.data() + pos + kHeaderSize, klen + vlen);
      if (crc32_bytes(crc_input.data(), crc_input.size()) != stored_crc) {
        break;  // Reject torn or corrupted tail record.
      }

      std::string key(reinterpret_cast<const char*>(buf.data() + pos + kHeaderSize), klen);
      std::string val(reinterpret_cast<const char*>(buf.data() + pos + kHeaderSize + klen), vlen);
      map_[std::move(key)] = std::move(val);
      pos += kHeaderSize + klen + vlen;
    }
    write_offset_ = pos;
    if (pos < buf.size()) {
      if (disk_.ftruncate(fd_, pos) < 0) return false;
      if (disk_.fsync(fd_) < 0) return false;
    }
    return true;
  }

  bool put(const std::string& key, const std::string& val, bool sync) {
    if (fd_ < 0) return false;
    uint32_t magic = kMagic;
    uint32_t klen = static_cast<uint32_t>(key.size());
    uint32_t vlen = static_cast<uint32_t>(val.size());

    std::vector<uint8_t> rec(kHeaderSize + klen + vlen);
    std::memcpy(rec.data(), &magic, 4);
    std::memcpy(rec.data() + 4, &klen, 4);
    std::memcpy(rec.data() + 8, &vlen, 4);
    std::memcpy(rec.data() + kHeaderSize, key.data(), klen);
    std::memcpy(rec.data() + kHeaderSize + klen, val.data(), vlen);

    std::vector<uint8_t> crc_input(8 + klen + vlen);
    std::memcpy(crc_input.data(), rec.data() + 4, 8);
    std::memcpy(crc_input.data() + 8, rec.data() + kHeaderSize, klen + vlen);
    uint32_t crc = crc32_bytes(crc_input.data(), crc_input.size());
    std::memcpy(rec.data() + 12, &crc, 4);

    int64_t written = disk_.pwrite(fd_, rec.data(), rec.size(), write_offset_);
    if (written != static_cast<int64_t>(rec.size())) return false;
    write_offset_ += rec.size();
    if (sync) {
      if (disk_.fsync(fd_) < 0) return false;
    }
    map_[key] = val;
    return true;
  }

  bool sync() {
    if (fd_ < 0) return false;
    return disk_.fsync(fd_) == 0;
  }

  std::optional<std::string> get(const std::string& key) const {
    auto it = map_.find(key);
    if (it == map_.end()) return std::nullopt;
    return it->second;
  }

  void close() {
    if (fd_ >= 0) {
      disk_.close(fd_);
      fd_ = -1;
    }
  }

 private:
  subsim::SimDisk& disk_;
  std::string path_;
  int fd_ = -1;
  uint64_t write_offset_ = 0;
  std::map<std::string, std::string> map_;
};

}  // namespace demo
