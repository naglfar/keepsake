// Prints the defaults of Kid3: built and run by kid3_defaults.py, against its installed library.
#include <KConfig>
#include <KConfigGroup>
#include <QCoreApplication>
#include <memory>
#include "isettings.h"
#include "fileconfig.h"
#include "tagconfig.h"
#include "formatconfig.h"
#include "guiconfig.h"
#include "mainwindowconfig.h"
#include "networkconfig.h"
#include "playlistconfig.h"
#include "importconfig.h"
#include "useractionsconfig.h"
#include "exportconfig.h"
#include "batchimportconfig.h"
#include "filterconfig.h"
#include "numbertracksconfig.h"
#include "findreplaceconfig.h"
#include "rendirconfig.h"
// Like KdeSettings of Kid3, without what is only state.
class Settings : public ISettings {
public:
  explicit Settings(const QString& p) : c(p, KConfig::SimpleConfig) {}
  void beginGroup(const QString& g, bool state = false) override { s = state; n = g; }
  void endGroup() override { n.clear(); }
  void setValue(const QString& k, const QVariant& v) override { if (!s) c.group(n).writeEntry(k, v); }
  QVariant value(const QString& k, const QVariant& d) const override { return s ? d : c.group(n).readEntry(k, d); }
  void remove(const QString& k) override { c.group(n).deleteEntry(k); }
  bool contains(const QString& k) const override { return !s && c.group(n).hasKey(k); }
  void sync() override { c.sync(); }
private:
  KConfig c; QString n; bool s = false;
};
template <class T> void dump(Settings& s, const char* what) { T t; t.readFromConfig(&s); t.writeToConfig(&s); fprintf(stderr, "%s\n", what); }
int main(int argc, char** argv) {
  QCoreApplication app(argc, argv);
  Settings s(app.arguments().at(1));
#define D(T) dump<T>(s, #T)
  D(FileConfig); D(TagConfig); D(FilenameFormatConfig); D(TagFormatConfig); D(GuiConfig);
  D(MainWindowConfig); D(NetworkConfig); D(PlaylistConfig); D(ImportConfig); D(UserActionsConfig);
  D(ExportConfig); D(BatchImportConfig); D(FilterConfig); D(NumberTracksConfig); D(FindReplaceConfig); D(RenDirConfig);
  s.sync();
}
