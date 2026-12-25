#pragma once

#include <algorithm>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include "faults.hpp"
#include "resources.hpp"
#include "rng.hpp"

namespace subsim {

enum class CrashModel {
  /// Only fsynced bytes survive; all unflushed writes vanish atomically.
  AtomicFsync,
  /// Unflushed writes may reach disk out of order (each independently kept or dropped).
  ReorderedUnflushed,
  /// Unflushed writes may be reordered AND partially written (torn mid-record / mid-sector).
  TornWrite,
};

/// Deterministic in-memory file system simulator with crash-consistency models.
class SimDisk {
 public:
  explicit SimDisk(FaultInjector* faults = nullptr, ResourceTracker* resources = nullptr)
      : faults_(faults), resources_(resources) {}

  int open(const std::string& path, bool create = true, bool truncate = false) {
    if (faults_ && faults_->should_fail("disk.open")) return -EIO;
    auto it = files_.find(path);
    if (it == files_.end()) {
      if (!create) return -ENOENT;
      FileState fs;
      fs.exists_live = true;
      fs.exists_durable = false;
      it = files_.emplace(path, std::move(fs)).first;
    } else if (!it->second.exists_live) {
      if (!create) return -ENOENT;
      it->second.exists_live = true;
      it->second.live_data.clear();
      it->second.pending.clear();
    }
    if (truncate) {
      it->second.live_data.clear();
      it->second.pending.push_back(PendingOp{PendingOp::Kind::Truncate, 0, {}});
    }
    int fd = next_fd_++;
    fds_.emplace(fd, path);
    if (resources_) resources_->acquire("fd", static_cast<uint64_t>(fd), path);
    return fd;
  }

  int close(int fd) {
    auto it = fds_.find(fd);
    if (it == fds_.end()) return -EBADF;
    fds_.erase(it);
    if (resources_) resources_->release("fd", static_cast<uint64_t>(fd));
    return 0;
  }

  int64_t pwrite(int fd, const void* buf, size_t len, uint64_t offset) {
    auto it = fds_.find(fd);
    if (it == fds_.end()) return -EBADF;
    if (faults_ && faults_->should_fail("disk.pwrite")) return -EIO;
    auto& file = files_.at(it->second);
    if (offset + len > file.live_data.size()) {
      file.live_data.resize(offset + len, 0);
    }
    if (len > 0) {
      std::memcpy(file.live_data.data() + offset, buf, len);
      PendingOp op;
      op.kind = PendingOp::Kind::Write;
      op.offset = offset;
      op.bytes.assign(static_cast<const uint8_t*>(buf),
                      static_cast<const uint8_t*>(buf) + len);
      file.pending.push_back(std::move(op));
    }
    return static_cast<int64_t>(len);
  }

  int64_t pread(int fd, void* buf, size_t len, uint64_t offset) {
    auto it = fds_.find(fd);
    if (it == fds_.end()) return -EBADF;
    if (faults_ && faults_->should_fail("disk.pread")) return -EIO;
    const auto& file = files_.at(it->second);
    if (offset >= file.live_data.size()) return 0;
    size_t avail = std::min(len, file.live_data.size() - static_cast<size_t>(offset));
    if (avail > 0) {
      std::memcpy(buf, file.live_data.data() + offset, avail);
    }
    return static_cast<int64_t>(avail);
  }

  int ftruncate(int fd, uint64_t new_size) {
    auto it = fds_.find(fd);
    if (it == fds_.end()) return -EBADF;
    if (faults_ && faults_->should_fail("disk.ftruncate")) return -EIO;
    auto& file = files_.at(it->second);
    file.live_data.resize(new_size, 0);
    file.pending.push_back(PendingOp{PendingOp::Kind::Truncate, new_size, {}});
    return 0;
  }

  int fsync(int fd) {
    auto it = fds_.find(fd);
    if (it == fds_.end()) return -EBADF;
    if (faults_ && faults_->should_fail("disk.fsync")) return -EIO;
    auto& file = files_.at(it->second);
    file.exists_durable = file.exists_live;
    file.durable_data = file.live_data;
    file.pending.clear();
    return 0;
  }

  int unlink(const std::string& path) {
    if (faults_ && faults_->should_fail("disk.unlink")) return -EIO;
    auto it = files_.find(path);
    if (it == files_.end() || !it->second.exists_live) return -ENOENT;
    it->second.exists_live = false;
    it->second.live_data.clear();
    it->second.pending.clear();
    return 0;
  }

  bool exists(const std::string& path) const {
    auto it = files_.find(path);
    return it != files_.end() && it->second.exists_live;
  }

  int64_t file_size(const std::string& path) const {
    auto it = files_.find(path);
    if (it == files_.end() || !it->second.exists_live) return -ENOENT;
    return static_cast<int64_t>(it->second.live_data.size());
  }

  std::vector<std::string> list_files() const {
    std::vector<std::string> out;
    for (const auto& kv : files_) {
      if (kv.second.exists_live) out.push_back(kv.first);
    }
    return out;
  }

  /// Simulate sudden power loss and reboot under the specified crash model.
  void crash_and_reboot(CrashModel model, Rng& rng) {
    fds_.clear();
    if (resources_) resources_->reset_live_on_crash();

    for (auto it = files_.begin(); it != files_.end();) {
      auto& file = it->second;
      if (model == CrashModel::AtomicFsync) {
        if (!file.exists_durable) {
          it = files_.erase(it);
          continue;
        }
        file.exists_live = true;
        file.live_data = file.durable_data;
        file.pending.clear();
        ++it;
        continue;
      }

      // ReorderedUnflushed or TornWrite
      bool survives = file.exists_durable || (!file.pending.empty() && rng.chance(0.8));
      if (!survives) {
        it = files_.erase(it);
        continue;
      }
      std::vector<uint8_t> recovered = file.durable_data;

      // Pick a candidate pending write to tear if model == TornWrite.
      int tear_idx = -1;
      if (model == CrashModel::TornWrite) {
        std::vector<int> write_indices;
        for (size_t i = 0; i < file.pending.size(); ++i) {
          if (file.pending[i].kind == PendingOp::Kind::Write &&
              file.pending[i].bytes.size() > 1) {
            write_indices.push_back(static_cast<int>(i));
          }
        }
        if (!write_indices.empty()) {
          tear_idx = write_indices[static_cast<size_t>(
              rng.next_below(write_indices.size()))];
        }
      }

      for (size_t i = 0; i < file.pending.size(); ++i) {
        const auto& op = file.pending[i];
        if (static_cast<int>(i) == tear_idx) {
          // Tear the write: keep prefix [1, len-1] bytes; if extending file,
          // either leave truncated OR zero-fill tail randomly.
          size_t full_len = op.bytes.size();
          size_t keep = 1 + static_cast<size_t>(rng.next_below(full_len - 1));
          bool zero_tail = rng.chance(0.5);
          size_t needed = op.offset + (zero_tail ? full_len : keep);
          if (needed > recovered.size()) recovered.resize(needed, 0);
          std::memcpy(recovered.data() + op.offset, op.bytes.data(), keep);
          continue;
        }
        if (!rng.chance(0.5)) continue;
        if (op.kind == PendingOp::Kind::Truncate) {
          recovered.resize(op.offset, 0);
        } else {
          if (op.offset + op.bytes.size() > recovered.size()) {
            recovered.resize(op.offset + op.bytes.size(), 0);
          }
          std::memcpy(recovered.data() + op.offset, op.bytes.data(), op.bytes.size());
        }
      }

      file.exists_live = true;
      file.exists_durable = true;
      file.live_data = recovered;
      file.durable_data = std::move(recovered);
      file.pending.clear();
      ++it;
    }
  }

 private:
  struct PendingOp {
    enum class Kind { Write, Truncate };
    Kind kind = Kind::Write;
    uint64_t offset = 0;
    std::vector<uint8_t> bytes;
  };

  struct FileState {
    bool exists_live = false;
    bool exists_durable = false;
    std::vector<uint8_t> live_data;
    std::vector<uint8_t> durable_data;
    std::vector<PendingOp> pending;
  };

  FaultInjector* faults_ = nullptr;
  ResourceTracker* resources_ = nullptr;
  int next_fd_ = 3;
  std::map<std::string, FileState> files_;
  std::map<int, std::string> fds_;
};

}  // namespace subsim
