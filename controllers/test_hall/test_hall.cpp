// test_hall: the hall around the field (protos/RCJHall.proto, protos/RCJAudience.proto).
// - each light preset is one DirectionalLight with its own intensity; "normale" is the light of
//   the worlds before the hall, "finestra" comes low from the side and casts shadows;
// - the audience stands outside the walls, is visual only (Pose and Shape, no Solid) and wears
//   shirts of many colours, yellow, blue and orange among them. The PROTOs are not generated
//   again after reading their inside: Webots R2025a crashes if a controller holds nodes of a
//   PROTO that is regenerated.
#include <cmath>
#include <set>
#include <string>

#include "sim_test/sim_test.h"

using simtest::check;

namespace {

webots::Node *rootOfType(webots::Supervisor &sup, const std::string &type) {
  webots::Field *children = sup.getRoot()->getField("children");
  for (int i = 0; i < children->getCount(); i++) {
    webots::Node *n = children->getMFNode(i);
    if (n->getTypeName() == type) return n;
  }
  return nullptr;
}

// Number of people, distinct shirt colours; false if someone is inside the walls or is a Solid.
bool audience(webots::Node *crowd, int *people, std::set<std::string> *shirts) {
  webots::Field *children = crowd->getBaseNodeField("children");
  *people = children->getCount();

  bool ok = true;
  for (int i = 0; i < *people; i++) {
    webots::Node *person = children->getMFNode(i);
    const double *p = person->getField("translation")->getSFVec3f();
    ok = ok && person->getTypeName() == "Pose" && (std::fabs(p[0]) > 1.235 + 0.25 || std::fabs(p[1]) > 0.93 + 0.25);
    webots::Node *torso = person->getField("children")->getMFNode(1);
    webots::Node *shape = torso->getField("children")->getMFNode(0);
    webots::Node *look = shape->getField("appearance")->getSFNode();
    const double *c = look->getField("baseColor")->getSFColor();
    char key[48];
    std::snprintf(key, sizeof key, "%.2f %.2f %.2f", c[0], c[1], c[2]);
    shirts->insert(key);
  }
  return ok;
}

}  // namespace

int main() {
  webots::Supervisor sup;
  sup.step(simtest::stepMs(sup));
  const char *presets[] = {"normale", "scarsa", "forte", "finestra"};
  const double intensity[] = {2, 0.6, 3.2, 2.4};
  for (int k = 0; k < 4; k++) {
    webots::Node *hall = rootOfType(sup, "RCJHall");
    if (!check(hall != nullptr, "world has an RCJHall")) return simtest::finish(sup, "test_hall");
    hall->getField("light")->setSFString(presets[k]);
    sup.step(simtest::stepMs(sup));
    hall = rootOfType(sup, "RCJHall");  // the PROTO was generated again
    const double I = hall->getBaseNodeField("intensity")->getSFFloat();
    const double *dir = hall->getBaseNodeField("direction")->getSFVec3f();
    const bool shadows = hall->getBaseNodeField("castShadows")->getSFBool();
    check(hall->getBaseTypeName() == "DirectionalLight" && std::fabs(I - intensity[k]) < 1e-9,
          "light \"%s\": a DirectionalLight of intensity %.2f", presets[k], I);
    if (k == 0) {
      const double amb = hall->getBaseNodeField("ambientIntensity")->getSFFloat();
      check(amb == 1 && dir[0] == 0.25 && dir[1] == 0.35 && dir[2] == -1 && !shadows,
            "\"normale\" is the old light (ambient 1, direction 0.25 0.35 -1, no shadows)");
    }
    if (k == 3)
      check(shadows && dir[0] < -0.5 && std::fabs(dir[2]) < 0.5, "\"finestra\": low from the side, with shadows");
  }

  webots::Node *crowd = rootOfType(sup, "RCJAudience");
  if (!check(crowd != nullptr, "world has an RCJAudience")) return simtest::finish(sup, "test_hall");
  int people = 0;
  std::set<std::string> shirts;
  check(audience(crowd, &people, &shirts), "everyone stands outside the walls, without physics");
  check(people >= 15, "%d people around the field", people);
  check(shirts.size() >= 6, "%zu colours of shirts", shirts.size());
  // The colours the rules warn about (docs/regolamento): goals and ball.
  check(shirts.count("1.00 0.82 0.10") && shirts.count("0.12 0.30 0.90") && shirts.count("1.00 0.45 0.05"),
        "yellow, blue and orange shirts among them");
  return simtest::finish(sup, "test_hall");
}
