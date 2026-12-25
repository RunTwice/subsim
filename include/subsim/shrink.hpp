#pragma once

#include <algorithm>
#include <cstddef>
#include <vector>

namespace subsim {

template <typename Op>
struct ShrinkResult {
  std::vector<Op> minimal;
  size_t original_size = 0;
  size_t trials = 0;
};

/// Delta-debugging (ddmin) sequence minimizer.
/// `reproduces_bug(candidate)` must return true iff `candidate` still triggers the failure.
template <typename Op, typename Pred>
ShrinkResult<Op> shrink_sequence(const std::vector<Op>& ops,
                                 Pred&& reproduces_bug,
                                 size_t max_trials = 2000) {
  ShrinkResult<Op> res;
  res.minimal = ops;
  res.original_size = ops.size();
  res.trials = 0;

  if (ops.size() <= 1) return res;

  size_t n = 2;
  while (res.minimal.size() >= 2 && res.trials < max_trials) {
    size_t len = res.minimal.size();
    size_t chunk_size = (len + n - 1) / n;
    bool reduced = false;

    // 1. Try complements (removing one chunk of size chunk_size).
    for (size_t start = 0; start < len && res.trials < max_trials; start += chunk_size) {
      size_t end = std::min(len, start + chunk_size);
      if (start == 0 && end == len) continue;
      std::vector<Op> cand;
      cand.reserve(len - (end - start));
      cand.insert(cand.end(), res.minimal.begin(), res.minimal.begin() + static_cast<ptrdiff_t>(start));
      cand.insert(cand.end(), res.minimal.begin() + static_cast<ptrdiff_t>(end), res.minimal.end());
      if (cand.empty()) continue;
      ++res.trials;
      if (reproduces_bug(cand)) {
        res.minimal = std::move(cand);
        n = std::max<size_t>(2, n - 1);
        reduced = true;
        break;
      }
    }
    if (reduced) continue;

    // 2. Try subsets (keeping only one chunk) when n > 2.
    if (n > 2) {
      for (size_t start = 0; start < len && res.trials < max_trials; start += chunk_size) {
        size_t end = std::min(len, start + chunk_size);
        std::vector<Op> cand(res.minimal.begin() + static_cast<ptrdiff_t>(start),
                             res.minimal.begin() + static_cast<ptrdiff_t>(end));
        if (cand.empty() || cand.size() == len) continue;
        ++res.trials;
        if (reproduces_bug(cand)) {
          res.minimal = std::move(cand);
          n = 2;
          reduced = true;
          break;
        }
      }
      if (reduced) continue;
    }

    if (n >= len) break;
    n = std::min(len, n * 2);
  }

  return res;
}

}  // namespace subsim
