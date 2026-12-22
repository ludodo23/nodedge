from PySide6.QtWidgets import QPushButton

from nodedge.nodedge_app_window import NodedgeAppWindow


def test_home_has_no_account_controls_and_workspace_navigation_works(qtbot, mocker):
    mocker.patch.object(NodedgeAppWindow, "closeEvent", lambda self, event: event.accept())
    window = NodedgeAppWindow()
    qtbot.addWidget(window)
    window.mainWidget.setSlideTransition(False)
    window.show()
    home = window.homepageWindow
    header = home.mainWidget.headerFrame
    menu = home.mainWidget.mainBodyFrame.leftMenuWidget
    assert set(menu.buttons) == {"Home", "Help", "Settings"}
    texts = {QPushButton.text(button).lower() for button in header.findChildren(QPushButton)}
    assert not texts.intersection({"sign in", "sign up", "sign out", "login", "account"})
    header.nodedgeButton.click()
    assert window.mainWidget.currentIndex() == window.mainWidget.indexOf(window.mdiWindow)
    window.mainWidget.setCurrentWidget(home)
    header.datsButton.click()
    assert window.mainWidget.currentIndex() == window.mainWidget.indexOf(window.datsWindow)
