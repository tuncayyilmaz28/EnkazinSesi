/*
 * SismoAg - Kolon hasar karar mantigi
 * Arduino'ya bagimli degildir; ayni kod bilgisayarda da derlenip test edilir
 * (bkz. tests/test_damage_logic.cpp).
 *
 * Eski yontem |  |a| - g  | hesapliyordu. Yatay sarsinti g'ye dik oldugu icin
 * vektor buyuklugunu neredeyse degistirmez: 1.5 m/s^2 yatay ivme yalnizca
 * yaklasik 0.11 m/s^2 sapma uretir. Burada yercekimi vektoru cikarilir,
 * boylece her yondeki sarsinti ayni duyarlilikla olculur.
 */
#pragma once

#include <math.h>
#include <stdint.h>

namespace sismoag {

struct LogicConfig {
  float sampleRateHz = 100.0f;
  float shakeThreshold = 1.5f;    // m/s^2, dinamik ivme esigi
  uint16_t shakeMinHits = 3;      // tek orneklik gurultuyu elemek icin ardisik asim sayisi
  uint32_t shakeHoldMs = 10000;   // sarsinti bittikten sonra S durumunda kalma suresi
  float gravityTauS = 2.0f;       // yercekimi kestiriminin zaman sabiti
  float damageTiltDeg = 3.0f;     // kalici egim: Hasarli (maket deneyleriyle dogrulanmali)
  float collapseTiltDeg = 45.0f;  // kalici egim: Yikildi
  uint32_t tiltPersistMs = 1000;  // egim esigi bu sure boyunca asilmali
  uint16_t maxReadFails = 10;     // ust uste okuma hatasi: sensor kayip
};

enum class ColumnState : char {
  Normal = 'N',
  Shaking = 'S',
  Damaged = 'H',
  Collapsed = 'Y',
  NoData = 'K'
};

inline uint8_t severity(ColumnState s) {
  switch (s) {
    case ColumnState::Collapsed: return 4;
    case ColumnState::Damaged:   return 3;
    case ColumnState::Shaking:   return 2;
    case ColumnState::NoData:    return 1;
    default:                     return 0;
  }
}

class ColumnTracker {
 public:
  void begin(const LogicConfig& cfg, float bx, float by, float bz,
             ColumnState restored = ColumnState::Normal) {
    cfg_ = cfg;
    bx_ = gx_ = bx;
    by_ = gy_ = by;
    bz_ = gz_ = bz;
    baseMag_ = sqrtf(bx * bx + by * by + bz * bz);
    latched_ = restored;
    connected_ = true;
    hits_ = 0;
    fails_ = 0;
    damageMs_ = 0;
    collapseMs_ = 0;
    shakeLeftMs_ = 0;
    peak_ = 0.0f;
    tilt_ = 0.0f;
    float dt = 1.0f / cfg_.sampleRateHz;
    alpha_ = dt / (cfg_.gravityTauS + dt);
    stepMs_ = (uint32_t)(1000.0f / cfg_.sampleRateHz + 0.5f);
  }

  void markDisconnected() {
    connected_ = false;
  }

  void update(bool readOk, float ax, float ay, float az) {
    if (!readOk) {
      if (fails_ < cfg_.maxReadFails) fails_++;
      if (fails_ >= cfg_.maxReadFails) connected_ = false;
      return;
    }
    fails_ = 0;
    connected_ = true;

    float dx = ax - gx_, dy = ay - gy_, dz = az - gz_;
    float dyn = sqrtf(dx * dx + dy * dy + dz * dz);
    if (dyn > peak_) peak_ = dyn;

    // Dusuk geciren yercekimi kestirimi: salinim ortalanir, kalici egim kalir
    gx_ += alpha_ * dx;
    gy_ += alpha_ * dy;
    gz_ += alpha_ * dz;

    if (dyn > cfg_.shakeThreshold) {
      if (hits_ < cfg_.shakeMinHits) hits_++;
    } else {
      hits_ = 0;
    }
    if (hits_ >= cfg_.shakeMinHits) {
      shakeLeftMs_ = cfg_.shakeHoldMs;
    } else if (shakeLeftMs_ > stepMs_) {
      shakeLeftMs_ -= stepMs_;
    } else {
      shakeLeftMs_ = 0;
    }

    tilt_ = angleToBase();
    latchTilt();
  }

  ColumnState state() const {
    // Mühür once gelir: sensor kopsa da Y/H kaybolmaz
    if (latched_ == ColumnState::Collapsed || latched_ == ColumnState::Damaged) {
      return latched_;
    }
    if (!connected_) return ColumnState::NoData;
    return shakeLeftMs_ > 0 ? ColumnState::Shaking : ColumnState::Normal;
  }

  ColumnState latched() const { return latched_; }
  float tiltDeg() const { return tilt_; }
  float peak() const { return peak_; }
  void clearPeak() { peak_ = 0.0f; }

 private:
  float angleToBase() const {
    float gm = sqrtf(gx_ * gx_ + gy_ * gy_ + gz_ * gz_);
    if (gm < 0.001f || baseMag_ < 0.001f) return 0.0f;
    float c = (gx_ * bx_ + gy_ * by_ + gz_ * bz_) / (gm * baseMag_);
    if (c > 1.0f) c = 1.0f;
    if (c < -1.0f) c = -1.0f;
    return acosf(c) * 57.29578f;
  }

  void latchTilt() {
    collapseMs_ = tilt_ > cfg_.collapseTiltDeg ? collapseMs_ + stepMs_ : 0;
    damageMs_ = tilt_ > cfg_.damageTiltDeg ? damageMs_ + stepMs_ : 0;
    if (collapseMs_ >= cfg_.tiltPersistMs) {
      latched_ = ColumnState::Collapsed;
    } else if (damageMs_ >= cfg_.tiltPersistMs && latched_ != ColumnState::Collapsed) {
      latched_ = ColumnState::Damaged;
    }
  }

  LogicConfig cfg_;
  float bx_ = 0, by_ = 0, bz_ = 0, baseMag_ = 0;
  float gx_ = 0, gy_ = 0, gz_ = 0;
  float alpha_ = 0.005f;
  float peak_ = 0, tilt_ = 0;
  uint32_t stepMs_ = 10, shakeLeftMs_ = 0, damageMs_ = 0, collapseMs_ = 0;
  uint16_t hits_ = 0, fails_ = 0;
  bool connected_ = false;
  ColumnState latched_ = ColumnState::Normal;
};

// Hava suresi butcesi (token bucket): saatlik %1 gorev dongusunu asmadan
// kritik alarmlarin art arda tekrar gonderilmesine izin verir.
class DutyBudget {
 public:
  explicit DutyBudget(float dutyPercent = 1.0f, uint32_t burstMs = 8000)
      : rate_(dutyPercent / 100.0f), capMs_((float)burstMs), tokensMs_((float)burstMs) {}

  void refill(uint32_t elapsedMs) {
    tokensMs_ += elapsedMs * rate_;
    if (tokensMs_ > capMs_) tokensMs_ = capMs_;
  }
  bool canSend(uint32_t airtimeMs) const { return tokensMs_ >= (float)airtimeMs; }
  void spend(uint32_t airtimeMs) { tokensMs_ -= (float)airtimeMs; }

 private:
  float rate_, capMs_, tokensMs_;
};

}  // namespace sismoag
