// Kolon karar mantigi birim testleri. Ornek derleme:
//   g++ -std=c++17 -I../Sender_Node test_damage_logic.cpp -o test_logic
#include <cstdio>
#include <cmath>
#include "damage_logic.h"

using namespace sismoag;

static int failures = 0;
#define CHECK(c) do { if (!(c)) { printf("HATA satir %d: %s\n", __LINE__, #c); failures++; } } while (0)

static const float G = 9.81f;
static const float PI_F = 3.14159265f;

static ColumnTracker fresh() {
  ColumnTracker t;
  t.begin(LogicConfig(), 0, 0, G);
  return t;
}

static void still(ColumnTracker& t, int n) {
  for (int i = 0; i < n; i++) t.update(true, 0, 0, G);
}

static void horizontal(ColumnTracker& t, float amp, float hz, int n) {
  for (int i = 0; i < n; i++) {
    float x = amp * sinf(2 * PI_F * hz * i / 100.0f);
    t.update(true, x, 0, G);
  }
}

static void tilted(ColumnTracker& t, float deg, int n) {
  float r = deg * PI_F / 180.0f;
  for (int i = 0; i < n; i++) t.update(true, G * sinf(r), 0, G * cosf(r));
}

int main() {
  {  // Sessiz ortam
    auto t = fresh();
    still(t, 1000);
    CHECK(t.state() == ColumnState::Normal);
  }
  {  // Yatay sarsinti algilanmali (eski yontemin kacirdigi durum)
    auto t = fresh();
    horizontal(t, 3.0f, 2.0f, 300);
    CHECK(t.state() == ColumnState::Shaking);
  }
  {  // Tek ornek gurultu sarsinti sayilmamali
    auto t = fresh();
    still(t, 100);
    t.update(true, 20, 0, G);
    still(t, 5);
    CHECK(t.state() == ColumnState::Normal);
  }
  {  // Sarsinti bittikten sonra durum geri donmeli, muhurlenmemeli
    auto t = fresh();
    horizontal(t, 3.0f, 2.0f, 300);
    still(t, 1200);
    CHECK(t.state() == ColumnState::Normal);
  }
  {  // Siddetli sarsinti egim muhru olusturmamali
    auto t = fresh();
    horizontal(t, 8.0f, 2.0f, 2000);
    CHECK(t.latched() == ColumnState::Normal);
  }
  {  // Kalici egim: Hasarli
    auto t = fresh();
    tilted(t, 10.0f, 1500);
    CHECK(t.state() == ColumnState::Damaged);
  }
  {  // Devrilme: Yikildi ve muhurlu kalir
    auto t = fresh();
    tilted(t, 80.0f, 1500);
    CHECK(t.state() == ColumnState::Collapsed);
    still(t, 2000);
    CHECK(t.state() == ColumnState::Collapsed);
    for (int i = 0; i < 50; i++) t.update(false, 0, 0, 0);
    CHECK(t.state() == ColumnState::Collapsed);
  }
  {  // Calisirken kopan sensor K olur, Normal gorunmez
    auto t = fresh();
    still(t, 50);
    for (int i = 0; i < 50; i++) t.update(false, 0, 0, 0);
    CHECK(t.state() == ColumnState::NoData);
  }
  {  // Yeniden baslatma sonrasi muhur geri yuklenir
    ColumnTracker t;
    t.begin(LogicConfig(), 0, 0, G, ColumnState::Collapsed);
    still(t, 100);
    CHECK(t.state() == ColumnState::Collapsed);
  }
  {  // Hava suresi butcesi
    DutyBudget d(1.0f, 1000);
    CHECK(d.canSend(1000));
    d.spend(1000);
    CHECK(!d.canSend(100));
    d.refill(10000);
    CHECK(d.canSend(100));
  }
  printf(failures ? "%d test basarisiz\n" : "Tum testler gecti (%d hata)\n", failures);
  return failures ? 1 : 0;
}
