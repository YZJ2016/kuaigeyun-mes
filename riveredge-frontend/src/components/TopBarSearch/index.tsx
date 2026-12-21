import React, { useState, useMemo, useLayoutEffect, useRef, useCallback } from 'react';
import { App, Input, Dropdown } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import type { MenuDataItem } from '@ant-design/pro-components';
import type { MenuProps } from 'antd';
import { subscribeResizeBus } from '../../hooks/useResizeBus';
import { useTranslation } from 'react-i18next';
import { resolveDocumentByCode } from '../../services/documentTrackingResolve';
import type { DocumentCodeResolveItem } from '../../services/documentTrackingResolve';
import { canOpenLinkedDocumentDetail } from '../../apps/kuaizhizao/utils/linkedDocumentDetail';
import { useOptionalLinkedDocumentDetail } from '../linked-document-detail';

export interface TopBarSearchProps {
    menuData: MenuDataItem[];
    /** 聚焦未输入时展示的固定常用菜单路径（按顺序）；不传则取菜单前 8 项 */
    hotMenuPaths?: string[];
    isLightModeLightBg?: boolean;
    token?: any;
    placeholder?: string;
    /** 输入框高度（如侧栏 34px） */
    inputHeight?: number;
    /** 圆角（跟随系统传 token.borderRadius；胶囊形传 inputHeight/2 如 17） */
    borderRadius?: number;
    /** 右侧拟物按键提示，如 "/"（小尺寸灰色） */
    shortcutKey?: string;
    /** 侧栏模式：输入框透明背景、无聚焦光晕 */
    transparentBg?: boolean;
}

const DEFAULT_HOT_LIMIT = 8;
const DEFAULT_INPUT_WIDTH = 220;

const TopBarSearch: React.FC<TopBarSearchProps> = ({
    menuData,
    hotMenuPaths,
    isLightModeLightBg,
    token,
    placeholder,
    inputHeight = 32,
    borderRadius,
    shortcutKey,
    transparentBg,
}) => {
    const { t } = useTranslation();
    const { message } = App.useApp();
    const navigate = useNavigate();
    const linkedDocument = useOptionalLinkedDocumentDetail();
    const [searchValue, setSearchValue] = useState('');
    const [open, setOpen] = useState(false);
    /** 单号回车解析出的多类型候选：非空时下拉改为「先选单据类型」 */
    const [docCandidates, setDocCandidates] = useState<DocumentCodeResolveItem[] | null>(null);
    const [docResolving, setDocResolving] = useState(false);
    const [pinyinMatch, setPinyinMatch] = useState<((text: string, pattern: string) => any) | null>(null);
    const triggerRef = useRef<HTMLDivElement | null>(null);
    const [triggerWidth, setTriggerWidth] = useState(DEFAULT_INPUT_WIDTH);
    const pinyinWarmupRef = useRef(false);

    const warmupPinyin = useCallback(() => {
        if (pinyinWarmupRef.current) return;
        pinyinWarmupRef.current = true;
        import('../../utils/pinyin').then(({ ensurePinyinMatchLoaded }) => {
            ensurePinyinMatchLoaded()
                .then((fn) => {
                    if (fn) setPinyinMatch(() => fn);
                })
                .catch(() => {});
        });
    }, []);

    // 让下拉菜单宽度始终与输入框等宽
    useLayoutEffect(() => {
        const el = triggerRef.current;
        if (!el) return;

        const update = () => {
            const w = el.getBoundingClientRect().width;
            if (w && Number.isFinite(w)) setTriggerWidth(Math.round(w));
        };

        update();

        if (typeof ResizeObserver !== 'undefined') {
            const ro = new ResizeObserver(() => update());
            ro.observe(el);
            return () => ro.disconnect();
        }

        return subscribeResizeBus(update);
    }, []);

    // Flatten the menu data into a searchable list
    const flatMenuData = useMemo(() => {
        const flatten = (items: MenuDataItem[], parentPath: string[] = []): { name: string; path: string; parentPath: string[] }[] => {
            return items.reduce((acc, item) => {
                if (!item) return acc;

                const currentPath = [...parentPath];
                if (item.name) {
                    // Only add if it has a valid path (is a leaf node or clickable) and name
                    if (item.path && !item.hideInMenu && !item.hideInSearch) {
                        acc.push({
                            name: item.name,
                            path: item.path,
                            parentPath: currentPath
                        });
                    }
                }

                if (item.children) {
                    // Push current name to parent path for children
                    if (item.name) {
                        currentPath.push(item.name);
                    }
                    acc.push(...flatten(item.children, currentPath));
                }

                return acc;
            }, [] as { name: string; path: string; parentPath: string[] }[]);
        };
        return flatten(menuData);
    }, [menuData]);

    // 未输入时的固定常用菜单（按 hotMenuPaths 顺序，未传则取前 N 项）
    const hotItems: MenuProps['items'] = useMemo(() => {
        const pathSet = hotMenuPaths?.length
            ? new Set(hotMenuPaths)
            : null;
        let list: { name: string; path: string; parentPath: string[] }[];
        if (pathSet) {
            const ordered = hotMenuPaths!
                .map(p => flatMenuData.find(m => m.path === p))
                .filter(Boolean) as { name: string; path: string; parentPath: string[] }[];
            // 如果当前租户菜单里缺少这些固定路由，回退到扁平菜单前 N 项，避免只显示“常用”标题
            list = ordered.length > 0 ? ordered : flatMenuData.slice(0, DEFAULT_HOT_LIMIT);
        } else {
            list = flatMenuData.slice(0, DEFAULT_HOT_LIMIT);
        }
        const renderLabel = (item: { name: string; path: string; parentPath: string[] }) => (
            <div style={{ display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontWeight: 500 }}>{item.name}</span>
                {item.parentPath.length > 0 && (
                    <span style={{ fontSize: '12px', color: '#888' }}>
                        {item.parentPath.join(' > ')}
                    </span>
                )}
            </div>
        );
        const makeClick = (path: string) => () => {
            navigate(path);
            setOpen(false);
            setSearchValue('');
        };
        return [
            { key: '__hot_title__', label: <span style={{ fontSize: 12, color: '#888' }}>{t('ui.common.frequentlyUsed')}</span>, disabled: true },
            ...list.map(item => ({
                key: item.path,
                label: renderLabel(item),
                onClick: makeClick(item.path)
            }))
        ];
    }, [flatMenuData, hotMenuPaths, navigate]);

    const items: MenuProps['items'] = useMemo(() => {
        // 单号命中多种单据：先选类型再进入详情
        if (docCandidates?.length) {
            return docCandidates.map((item) => ({
                key: `${item.document_type}:${item.document_id}`,
                label: (
                    <div style={{ display: 'flex', flexDirection: 'column' }}>
                        <span style={{ fontWeight: 500 }}>
                            {t(`components.documentTrackingPanel.docType.${item.document_type}`, {
                                defaultValue: item.document_type,
                            })}
                        </span>
                        <span style={{ fontSize: '12px', color: '#888' }}>{item.document_code}</span>
                    </div>
                ),
                onClick: () => {
                    linkedDocument?.openLinkedDocumentDetail(item.document_type, item.document_id);
                    setDocCandidates(null);
                    setSearchValue('');
                    setOpen(false);
                },
            }));
        }
        if (!searchValue.trim()) return hotItems;
        const lowerValue = searchValue.toLowerCase();

        const matched = flatMenuData
            .filter(item => {
                const name = item.name.toLowerCase();
                // Match by name or pinyin (including first letters, when pinyin-pro loaded)
                return name.includes(lowerValue) || (!!pinyinMatch && !!pinyinMatch(item.name, searchValue));
            })
            .slice(0, 10);

        if (!matched.length) {
            return [
                {
                    key: '__search_empty__',
                    disabled: true,
                    label: (
                        <span style={{ fontSize: 12, color: '#888' }}>
                            {pinyinMatch ? t('common.noData') : t('ui.search.menuPinyinLoading')}
                        </span>
                    ),
                },
            ];
        }

        return matched.map(item => ({
                key: item.path,
                label: (
                    <div style={{ display: 'flex', flexDirection: 'column' }}>
                        <span style={{ fontWeight: 500 }}>{item.name}</span>
                        {item.parentPath.length > 0 && (
                            <span style={{ fontSize: '12px', color: '#888' }}>
                                {item.parentPath.join(' > ')}
                            </span>
                        )}
                    </div>
                ),
                onClick: () => {
                    navigate(item.path);
                    setOpen(false);
                    setSearchValue('');
                }
            }));
    }, [searchValue, flatMenuData, hotItems, navigate, pinyinMatch, t, docCandidates, linkedDocument]);

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        const value = e.target.value;
        setSearchValue(value);
        setDocCandidates(null);
        warmupPinyin();
        setOpen(true);
    };

    /**
     * 单号快速搜索（16-45 / 16-60）：输入完整单号回车，按 resolve-by-code 精确匹配。
     * 一种可打开单据直接进入详情；多种类型先选择；查不到或无权打开时提示。
     * 不完整关键字不会被当成单号打开（后端只做精确匹配）。
     */
    const handlePressEnter = useCallback(async () => {
        const code = searchValue.trim();
        if (!code || docResolving) return;
        setDocResolving(true);
        try {
            const res = await resolveDocumentByCode(code);
            const openable = (res.items ?? []).filter((item) =>
                canOpenLinkedDocumentDetail(item.document_type),
            );
            if (openable.length === 1) {
                const hit = openable[0];
                const opened =
                    linkedDocument?.openLinkedDocumentDetail(hit.document_type, hit.document_id) ??
                    false;
                if (opened) {
                    setDocCandidates(null);
                    setSearchValue('');
                    setOpen(false);
                } else {
                    message.warning(t('components.topBarSearch.documentDetailUnavailable'));
                }
            } else if (openable.length > 1) {
                setDocCandidates(openable);
                setOpen(true);
            } else {
                setDocCandidates(null);
                message.warning(t('components.topBarSearch.documentNotFound', { code }));
            }
        } catch {
            message.error(t('components.topBarSearch.documentResolveFailed'));
        } finally {
            setDocResolving(false);
        }
    }, [searchValue, docResolving, linkedDocument, message, t]);

    /** 点击菜单项前先阻止输入失焦，避免下拉在 mousedown 前被关掉 */
    const dropdownRender = useCallback(
        (menu: React.ReactNode) => (
            <div
                className="topbar-search-dropdown-panel"
                onMouseDown={(e) => e.preventDefault()}
            >
                {menu}
            </div>
        ),
        [],
    );

    const resolvedRadius = borderRadius ?? (inputHeight >= 40 ? 8 : 16);
    const inputStyle: React.CSSProperties = {
        width: '100%',
        height: inputHeight,
        borderRadius: resolvedRadius,
        backgroundColor: transparentBg ? 'transparent' : (isLightModeLightBg ? token?.colorFillTertiary : 'rgba(255, 255, 255, 0.1)'),
        color: isLightModeLightBg ? 'rgba(0, 0, 0, 0.85)' : 'rgba(255, 255, 255, 0.85)',
        border: 'none',
    };

    // 拟物按键：与键盘快捷键弹窗一致，浅灰底+细边框+底边阴影，不突兀
    const shortcutKeySuffix = shortcutKey ? (
        <span
            className="topbar-search-shortcut-key"
            style={{
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                minWidth: 20,
                height: 20,
                padding: '2px 0 0 0',
                marginRight: 0,
                boxSizing: 'border-box',
                borderRadius: 4,
                background: token?.colorFillQuaternary ?? '#f5f5f5',
                border: '1px solid var(--river-border-color)',
                boxShadow: `0 1px 0 ${token?.colorBorder ?? '#d9d9d9'}`,
                color: '#8c8c8c', // 灰度色
                fontSize: 12,
                fontFamily: '"JetBrains Mono", "Cascadia Code", Consolas, monospace',
                fontWeight: 500,
            }}
        >
            {shortcutKey}
        </span>
    ) : null;

    /** 有输入时显示 allowClear；无输入时保留快捷键后缀，与列表模糊搜索一致 */
    const inputSuffix = searchValue.trim() ? null : shortcutKeySuffix;

    return (
        <Dropdown
            menu={{ items, style: { width: triggerWidth } }}
            open={
                open
                && (searchValue.trim().length > 0
                    || (hotItems?.length || 0) > 1)
            }
            onOpenChange={(visible) => {
                setOpen(visible);
            }}
            dropdownRender={dropdownRender}
            styles={{ root: { width: '100%', minWidth: 0 } }}
            destroyOnHidden
        >
            <div ref={triggerRef} style={{ width: '100%', minWidth: 0 }}>
                <Input
                    prefix={
                        <SearchOutlined
                            style={{
                                fontSize: 16,
                                color: transparentBg && !isLightModeLightBg ? 'rgba(255,255,255,0.65)' : undefined,
                            }}
                        />
                    }
                    placeholder={placeholder ?? t('ui.placeholder.searchMenu')}
                    suffix={inputSuffix}
                    allowClear
                    style={inputStyle}
                    value={searchValue}
                    onChange={handleChange}
                    onPressEnter={handlePressEnter}
                    onFocus={() => {
                        warmupPinyin();
                        setOpen(true);
                    }}
                />
            </div>
        </Dropdown>
    );
};

export default TopBarSearch;
